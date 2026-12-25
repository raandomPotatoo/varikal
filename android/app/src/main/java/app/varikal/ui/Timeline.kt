package app.varikal.ui

import android.graphics.Paint
import android.graphics.Typeface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.varikal.core.*
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/** What a finger is on. [side] is start, end or empty for the middle. */
private class Grip(val kind: String, val id: String, val index: Int, val side: String, val from: Double, val to: Double)

/** How much of the timeline is seen. Shared, so that buttons can zoom too. */
class Zoom { var pps by mutableFloatStateOf(0f); var fitted = "" }

/**
 * The timeline. The playhead stays in the middle and the song moves under it, so everything can be done with one thumb:
 * drag to move through the song, tap to choose, then drag what is chosen or one of its ends. Two fingers zoom.
 */
@Composable
fun Timeline(s: Studio, zoom: Zoom, now: () -> Double, modifier: Modifier = Modifier) {
    s.rev; s.shaped
    val l = look; val feel = LocalHapticFeedback.current; val p = s.project; val lanes = p.tracks().keys.toList()
    val face = LocalContext.current.assets.let { a -> remember { Typeface.createFromAsset(a, "fonts/VarikalUI-SemiBold.ttf") } }
    var snapAt by remember { mutableStateOf<Double?>(null) }; var up by remember { mutableFloatStateOf(0f) }
    val seams = p.shots.size
    Canvas(modifier.inset(18.dp).semantics { contentDescription = "Timeline"; stateDescription = "At ${clock(now())} of ${clock(s.length)}, ${p.cues.size} captions, $seams clips"
        customActions = listOf(CustomAccessibilityAction("Next caption") { step(s, 1); true }, CustomAccessibilityAction("Caption before") { step(s, -1); true }) }
        .pointerInput(lanes, s.folder) {
            val ruler = 24.dp.toPx(); val touch = 22.dp.toPx()
            fun time(x: Float) = s.player.position + (x - size.width / 2) / zoom.pps
            fun rows() = Rows(this, size.height.toFloat(), lanes, s)
            awaitEachGesture {
                val down = awaitFirstDown(); val at = down.position; val t0 = time(at.x); val r = rows(); val y = at.y + up
                // what is under the finger
                fun ends(kind: String, id: String, i: Int, a: Double, b: Double, chosen: Boolean): Grip? {
                    val px = zoom.pps; val xa = (a - t0) * px; val xb = (b - t0) * px; val reach = if (chosen) touch else 0f
                    if (xa > reach || xb < -reach) return null
                    val inner = min(touch * .6f, ((b - a) * px / 3).toFloat())
                    return Grip(kind, id, i, if (!chosen) "" else if (xa > -inner) "start" else if (xb < inner) "end" else "", a, b)
                }
                fun best(list: List<Grip?>) = list.filterNotNull().minByOrNull { g -> if (t0 in g.from..g.to) 0.0 else min(abs(t0 - g.from), abs(t0 - g.to)) }
                val q = s.project
                val grip: Grip? = if (at.y < ruler) null else if (y in r.cues) best(q.cues.map { ends("cue", it.id, 0, it.start, it.end, it.id in s.selected) })
                    else if (y in r.words) best(q.cues.filter { it.id in s.selected }.flatMap { c -> c.words.mapIndexed { i, w -> ends("word", c.id, i, w.start, w.end, i == s.word) } }) ?: best(q.cues.map { ends("cue", it.id, 0, it.start, it.end, false) })
                    else r.lanes.entries.firstOrNull { y in it.value }?.let { e -> best(q.tracks()[e.key].orEmpty().map { ends("clip", it.id, 0, it.offset, it.stop, it.id == s.clip) }) }
                val chosen = when (grip?.kind) { "cue" -> grip.id in s.selected; "word" -> grip.index == s.word; "clip" -> grip.id == s.clip; else -> false }
                val playing = s.player.playing; val start = s.player.position
                var mode = ""; var scale0 = zoom.pps; val group = s.selected
                while (true) {
                    val e = awaitPointerEvent()
                    if (e.changes.count { it.pressed } >= 2) {          // two fingers: zoom around the playhead
                        if (mode == "edit") { s.finish(false); snapAt = null }
                        if (mode != "zoom") { mode = "zoom"; scale0 = zoom.pps }
                        val k = e.calculateZoom(); if (k != 1f) zoom.pps = (zoom.pps * k).coerceIn(minPps(size.width, s.length), 900f)
                        e.calculateCentroid(); e.changes.forEach { it.consume() }; continue
                    }
                    val c = e.changes.firstOrNull { it.id == down.id } ?: e.changes.first()
                    val dx = c.position.x - at.x; val dy = c.position.y - at.y
                    if (mode.isEmpty() && (abs(dx) > viewConfiguration.touchSlop || abs(dy) > viewConfiguration.touchSlop)) {
                        if (abs(dy) > abs(dx) * 1.4f && r.tall > size.height) mode = "scroll"
                        else if (chosen && grip != null && s.tapping == null) { mode = "edit"; if (playing) s.player.pause()
                            s.begin(when (grip.kind) { "cue" -> if (grip.side.isEmpty()) "Move caption" else "Resize caption"; "word" -> "Move word"; else -> if (grip.side.isEmpty()) "Move clip" else "Trim clip" }); feel.performHapticFeedback(HapticFeedbackType.LongPress) }
                        else { mode = "scrub"; if (playing) s.player.pause() }
                    }
                    if (!c.pressed) {
                        when (mode) {
                            "edit" -> { if (grip!!.kind == "clip" && grip.side.isEmpty()) dropped(s, grip.id, grip.from + dx / zoom.pps, grip) else s.finish() }
                            "scrub" -> if (playing) s.player.play()
                            "" -> if (grip == null) { if (at.y < ruler) { s.player.seek(t0); s.view.refresh() } else { s.select(emptySet()); s.choose("") } }
                                else when (grip.kind) { "cue" -> { s.select(setOf(grip.id)); if (t0 !in grip.from..grip.to || now() !in grip.from..grip.to) { s.player.seek(grip.from + .02); s.view.refresh() } }
                                    "word" -> { s.word = if (s.word == grip.index && s.selected == setOf(grip.id)) -1 else grip.index; s.player.seek(grip.from); s.view.refresh() }
                                    else -> s.choose(if (s.clip == grip.id) "" else grip.id) }
                        }
                        snapAt = null; break
                    }
                    if (!c.positionChanged()) continue
                    when (mode) {
                        "scroll" -> { up = (up - (c.position.y - c.previousPosition.y)).coerceIn(0f, max(0f, r.tall - size.height)); c.consume() }
                        "scrub" -> { s.player.seek(start - dx / zoom.pps); s.view.refresh(); c.consume() }
                        "edit" -> { c.consume(); val was = snapAt; snapAt = drag(s, grip!!, (dx / zoom.pps).toDouble(), (9.dp.toPx() / zoom.pps).toDouble(), group); if (snapAt != null && snapAt != was) feel.performHapticFeedback(HapticFeedbackType.TextHandleMove) }
                    }
                }
            }
        }) {
        // The first look at a project shows about ten seconds, or all of a short one.
        val key = "${s.folder}"
        if (zoom.fitted != key || zoom.pps == 0f) { zoom.fitted = key; zoom.pps = max(minPps(size.width.toInt(), s.length), size.width / min(12.0, max(3.0, s.length)).toFloat()) }
        draw(s, l, zoom.pps, now(), lanes, face, snapAt, up)
    }
}

private fun minPps(width: Int, length: Double) = (width * .9 / max(1.0, length)).toFloat().coerceAtMost(200f)

fun step(s: Studio, by: Int) {
    val t = s.player.position; val c = if (by > 0) s.project.cues.firstOrNull { it.start > t + .05 } else s.project.cues.lastOrNull { it.start < t - .3 }
    s.player.seek(c?.start?.plus(.02) ?: if (by > 0) s.length else 0.0); s.view.refresh(); if (c != null && s.selected.isNotEmpty()) s.select(setOf(c.id))
}

/** Where each row is. */
private class Rows(d: androidx.compose.ui.unit.Density, high: Float, lanes: List<String>, s: Studio) {
    val cues: ClosedFloatingPointRange<Float>; val words: ClosedFloatingPointRange<Float>; val lanes = LinkedHashMap<String, ClosedFloatingPointRange<Float>>(); val tall: Float
    init { with(d) {
        val gap = 6.dp.toPx(); val top = 26.dp.toPx(); val n = lanes.size
        // Rows grow when there is room, as on a tablet, and scroll when there is not.
        val each = ((high - top - gap * (n + 3)) / (2.1f + n * 1.15f)).coerceIn(30.dp.toPx(), 62.dp.toPx())
        var y = top; cues = y..(y + each * 1.2f); y += each * 1.2f + gap; words = y..(y + each * .9f); y += each * .9f + gap
        for (k in lanes) { val h = each * if (k == "video") 1.2f else 1.1f; this@Rows.lanes[k] = y..(y + h); y += h + gap }
        tall = y + gap
    } }
}

/** Carries out a drag of what is chosen by [by] seconds. Returns the moment it has snapped to. */
private fun drag(s: Studio, g: Grip, by: Double, near: Double, group: Set<String>): Double? {
    var hit: Double? = null
    fun snapped(t: Double, stops: List<Double>): Double { if (!s.snap) return t; val b = stops.minByOrNull { abs(it - t) } ?: return t; return if (abs(b - t) <= near) b.also { hit = it } else t }
    val limit = s.length; val head = s.player.position
    s.live { p ->
        val stops = listOf(head, 0.0) + listOfNotNull(s.marks.first, s.marks.second)
        when (g.kind) {
            "cue" -> { val c = p.cue(g.id) ?: return@live; val others = p.cues.filter { it.id !in group }; val edges = stops + others.flatMap { listOf(it.start, it.end) } + c.words.flatMap { emptyList<Double>() }
                if (g.side.isEmpty()) {
                    var to = snapped(g.from + by, if (s.ripple) stops + others.filter { it.end <= g.from }.map { it.end } else edges)
                    if (hit == null) { val e = snapped(g.to + by, if (s.ripple) stops else edges); if (hit != null) to = e - (g.to - g.from) }
                    if (s.ripple) Edit.pushMove(p, group, to - g.from, limit)
                    else { val mine = p.cues.filter { it.id in group }; val a = mine.minOf { it.start }; val b = mine.maxOf { it.end }
                        val lo = (others.filter { it.end <= a + 1e-6 }.maxOfOrNull { it.end } ?: 0.0) - a; val hi = (others.filter { it.start >= b - 1e-6 }.minOfOrNull { it.start } ?: max(b, limit)) - b
                        val d = (to - g.from).coerceIn(min(lo, 0.0), max(hi, 0.0)); mine.forEach { it.shift(d) } }
                } else {
                    val to = snapped((if (g.side == "start") g.from else g.to) + by, if (s.ripple) stops else edges)
                    if (s.ripple) Edit.pushEnd(p, g.id, g.side, to, limit)
                    else if (g.side == "start") c.trim(start = max(others.filter { it.end <= g.from + 1e-6 }.maxOfOrNull { it.end } ?: 0.0, to))
                    else c.trim(end = min(others.filter { it.start >= g.to - 1e-6 }.minOfOrNull { it.start } ?: limit, to))
                } }
            "word" -> { val c = p.cue(g.id) ?: return@live; val w = c.words[g.index]
                if (g.side.isEmpty()) { val lo = c.words.getOrNull(g.index - 1)?.end ?: c.start; val hi = c.words.getOrNull(g.index + 1)?.start ?: c.end; val d = (snapped(g.from + by, stops) - g.from).coerceIn(lo - g.from, max(lo - g.from, hi - g.to)); w.start += d; w.end += d }
                else { val to = snapped((if (g.side == "start") g.from else g.to) + by, stops)
                    if (s.ripple) Edit.pushWord(p, g.id, g.index, g.side, to, limit) else word(c, g.index, g.side, to) } }
            else -> { val x = p.piece(g.id) ?: return@live; val mine = Edit.group(p, g.id).map { it.id }.toSet()
                val edges = stops + p.pieces.filter { it.id !in mine }.flatMap { listOf(it.offset, it.stop) }
                if (g.side.isEmpty()) { var to = snapped(g.from + by, edges); if (hit == null) { val e = snapped(g.to + by, edges); if (hit != null) to = e - x.long }; s.moveClip(p, g.id, to) }
                else { val to = snapped((if (g.side == "start") g.from else g.to) + by, edges)
                    if (s.ripple) Edit.stretch(p, g.id, g.side, to) { s.fileLength(it) }
                    else { val (ids, lo, hi) = Edit.edgeLimits(p, g.id, g.side) { s.fileLength(it) }; Edit.moveEdge(p, ids, g.side, min(hi, max(lo, to))) } } }
        }
    }
    return hit
}

private fun word(c: Cue, i: Int, side: String, t: Double) {
    val w = c.words[i]
    if (side == "start") { val b = c.words.getOrNull(i - 1); val joined = b != null && w.start - b.end < .021
        w.start = min(w.end - MIN_WORD, max(if (b == null) c.start else if (joined) b.start + MIN_WORD else b.end, t)); if (joined) b!!.end = w.start }
    else { val a = c.words.getOrNull(i + 1); val joined = a != null && a.start - w.end < .021
        w.end = max(w.start + MIN_WORD, min(if (a == null) c.end else if (joined) a.end - MIN_WORD else a.start, t)); if (joined) a!!.start = w.end }
}

/** A clip let go beyond its neighbour takes its place there. */
private fun dropped(s: Studio, id: String, at: Double, g: Grip) {
    val before = s.project.piece(id)?.offset ?: 0.0
    if (abs(before - at) < .15) { s.finish(); return }
    s.finish(false)
    val middle = at + (g.to - g.from) / 2
    val seam = Edit.seams(s.project, id).minByOrNull { abs(it - if (at > g.from) at + (g.to - g.from) else at) }
    val crossed = s.project.tracks()[s.project.piece(id)!!.track]!!.any { it.id != id && middle > it.offset && middle < it.stop }
    if (seam != null && crossed) s.edit("Move clip") { Edit.reorder(it, id, seam) } else s.edit("Move clip") { s.moveClip(it, id, at) }
}

private fun DrawScope.draw(s: Studio, l: Look, pps: Float, t: Double, lanes: List<String>, face: Typeface, snap: Double?, up: Float) {
    val p = s.project; val mid = size.width / 2; fun x(v: Double) = mid + ((v - t) * pps).toFloat()
    val a = t - mid / pps; val b = t + mid / pps; val r = Rows(this, size.height, lanes, s); val top = 24.dp.toPx(); val round = 9.dp.toPx()
    val ink = Paint(Paint.ANTI_ALIAS_FLAG).apply { typeface = face }
    fun say(text: String, x: Float, y: Float, sp: Float, c: Color, left: Float, right: Float) { if (right - left < 8.dp.toPx()) return; ink.textSize = sp.sp.toPx(); ink.color = c.toArgb()
        clipRect(left, 0f, right, size.height) { drawContext.canvas.nativeCanvas.drawText(text, x, y, ink) } }
    val end = s.length
    clipRect(0f, top, size.width, size.height) {
        s.marked?.let { (m, n) -> drawRect(l.accentSoft.copy(alpha = .8f), Offset(x(m), top), Size(x(n) - x(m), size.height)) }
        fun Rect.moved() = translate(0f, -up)
        // captions
        for (c in p.cues) { if (c.end < a || c.start > b) continue; val on = c.id in s.selected; val q = Rect(x(c.start) + 1, r.cues.start, max(x(c.end) - 1, x(c.start) + 4), r.cues.endInclusive).moved()
            block(q, if (on) listOf(Hue.VIOLET.a, Hue.VIOLET.b) else listOf(l.float, l.top), l, round, on)
            val sung = t >= c.start && t < c.end; say(c.text.replace('\n', ' '), max(q.left, 4f) + 9.dp.toPx(), q.center.y + 5.dp.toPx(), 13f, if (on) Color.White else if (sung) l.accent else l.text, q.left, q.right - 4) }
        // the words of the chosen caption, or of the one being sung
        val open = p.cues.filter { it.id in s.selected }.ifEmpty { p.cuesAt(t) }
        for (c in open) c.words.forEachIndexed { i, w -> if (w.end >= a && w.start <= b) { val on = i == s.word && c.id in s.selected; val q = Rect(x(w.start) + 1, r.words.start, max(x(w.end) - 1, x(w.start) + 3), r.words.endInclusive).moved()
            val lit = t >= w.start && t < w.end; block(q, if (on) listOf(Hue.PINK.a, Hue.PINK.b) else if (lit) listOf(l.accentSoft, l.accentSoft) else listOf(l.top, l.bottom), l, round * .8f, on)
            say(w.text, q.left + 6.dp.toPx(), q.center.y + 4.dp.toPx(), 11.5f, if (on) Color.White else l.text, q.left, q.right)
            if (w.conf < .35) drawRect(l.check, Offset(q.left + 5, q.bottom - 5), Size(max(0f, q.width - 10), 3f)) } }
        // clips
        val info = s.info
        for ((name, row) in r.lanes) for (c in p.tracks()[name].orEmpty()) { if (c.stop < a || c.offset > b) continue; val on = c.id == s.clip; val q = Rect(x(c.offset) + 1, row.start, x(c.stop) - 1, row.endInclusive).moved()
            val sound = c as? Sound; val quiet = sound?.muted == true || s.solo.isNotEmpty() && sound != null && sound.track != s.solo
            val hue = if (sound == null) Hue.ORANGE else if (sound.name.startsWith("Voice")) Hue.PINK else Hue.BLUE
            block(q, if (on) listOf(hue.a, hue.b) else listOf(l.float, l.bottom), l, round, on)
            if (sound != null) wave(s.shape(p.fileOf(c)), c, q, pps, max(a, c.offset), min(b, c.stop), if (on) Color.White.copy(alpha = .85f) else hue.a.copy(alpha = if (quiet) .3f else .95f))
            else if (!on) drawRoundRect(hue.brush, Offset(q.left + 4, q.top + 4), Size(max(0f, q.width - 8), 4.dp.toPx()), CornerRadius(2.dp.toPx()))
            val text = if (sound == null) (if (info?.hasVideo == true) "Picture" else "") + (if (c.speed != 1.0) " ${(c.speed * 100).toInt()} %" else "") else (if (sound.extra) sound.name else "Original") + if (sound.muted) ", silent" else ""
            val wide = with(ink) { textSize = 11.sp.toPx(); measureText(text) }; val lx = max(q.left, 0f) + 8.dp.toPx()
            if (sound != null && q.right - lx > wide) drawRoundRect((if (on) hue.a else l.float).copy(alpha = .82f), Offset(lx - 4, q.top + 3), Size(wide + 8, 15.dp.toPx()), CornerRadius(6f))
            say(text, lx, q.top + if (sound == null) q.height / 2 + 4.dp.toPx() else 14.dp.toPx(), 11f, if (on) Color.White else l.muted, q.left, q.right)
            for ((into, long) in listOf(true to c.fadeIn, false to c.fadeOut)) if (long > 0) { val fx = x(if (into) c.offset + long else c.stop - long); drawLine(l.playhead, Offset(if (into) q.left else q.right, q.bottom), Offset(fx, q.top), 2f) } }
        // outside the finished video
        if (x(0.0) > 0) drawRect(l.windowB.copy(alpha = .65f), Offset(0f, top), Size(x(0.0), size.height)); if (x(end) < size.width) drawRect(l.windowB.copy(alpha = .65f), Offset(x(end), top), Size(size.width - x(end), size.height))
    }
    // the ruler
    val every = listOf(.1, .2, .5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 300.0, 600.0).firstOrNull { it * pps > 62.dp.toPx() } ?: 1800.0
    ink.textSize = 10.5.sp.toPx()
    for (k in max(0, floor(a / every).toInt())..ceil(min(b, end) / every).toInt()) { val v = k * every; if (v > end + .01) break; val q = x(v); drawLine(l.faint, Offset(q, top - 6.dp.toPx()), Offset(q, top - 1), 1.5f)
        val text = if (every < 1) clock(v) else "%d:%02d".format((v / 60).toInt(), (v % 60).toInt()); say(text, q + 5, 14.dp.toPx(), 10.5f, l.muted, 0f, size.width); drawLine(l.line, Offset(x(v + every / 2), top - 4.dp.toPx()), Offset(x(v + every / 2), top - 1), 1f) }
    for ((m, edge) in listOf(s.marks.first to 1, s.marks.second to -1)) if (m != null) { drawLine(l.accent, Offset(x(m), 4f), Offset(x(m), size.height), 2.dp.toPx()); drawRect(l.accent, Offset(if (edge > 0) x(m) else x(m) - 7.dp.toPx(), 4f), Size(7.dp.toPx(), 9.dp.toPx())) }
    if (snap != null) drawLine(l.check, Offset(x(snap), top), Offset(x(snap), size.height), 2.dp.toPx())
    // the playhead
    drawLine(l.playhead, Offset(mid, 6.dp.toPx()), Offset(mid, size.height - 2), 2.dp.toPx()); drawCircle(l.playhead, 5.dp.toPx(), Offset(mid, 8.dp.toPx())); drawCircle(Color.White, 2.dp.toPx(), Offset(mid, 8.dp.toPx()))
}

private fun DrawScope.block(q: Rect, fill: List<Color>, l: Look, r: Float, on: Boolean) {
    val c = CornerRadius(min(r, q.width / 2)); if (q.right < 0 || q.left > size.width) return
    drawRoundRect(l.shade.copy(alpha = .35f), q.topLeft + Offset(1.5f, 3f), q.size, c)
    drawRoundRect(Brush.verticalGradient(fill, q.top, q.bottom), q.topLeft, q.size, c); drawRoundRect(l.rim, q.topLeft, q.size, c, Stroke(1.5f))
    if (on && q.width > 26.dp.toPx()) for (x in listOf(q.left + 5.dp.toPx(), q.right - 8.dp.toPx())) drawRoundRect(Color.White.copy(alpha = .9f), Offset(x, q.center.y - q.height * .22f), Size(3.dp.toPx(), q.height * .44f), CornerRadius(4f))
}

private fun DrawScope.wave(shape: FloatArray?, c: Piece, q: Rect, pps: Float, a: Double, b: Double, ink: Color) {
    if (shape == null || b <= a) return
    val step = 3.dp.toPx(); val n = ((b - a) * pps / step).toInt().coerceAtMost(2000); val x0 = q.left + ((a - c.offset) * pps).toFloat(); val h = q.height * .42f; val y = q.center.y + 3.dp.toPx()
    for (i in 0..n) { val t = c.source(a + i * step / pps); val from = (t * 200).toInt().coerceIn(0, shape.size); val to = (c.source(a + (i + 1) * step / pps) * 200).toInt().coerceIn(from, shape.size)
        var top = 0f; for (k in from until max(from + 1, to)) if (k < shape.size) top = max(top, shape[k]); val v = max(1.5f, h * top * c.level(a + i * step / pps).toFloat())
        val x = x0 + i * step; if (x > q.right - 2) break; drawLine(ink, Offset(x, y - v), Offset(x, y + v), step * .55f) }
}
