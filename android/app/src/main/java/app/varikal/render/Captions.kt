package app.varikal.render

import android.graphics.Bitmap
import android.graphics.BlurMaskFilter
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import app.varikal.core.Cue
import app.varikal.core.Project
import app.varikal.core.Style
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** What a word looks like at one moment: how far it is into being sung, finished, filled, visible and grown. */
data class WordState(val phase: Float, val done: Float, val fill: Float, val opacity: Float, val scale: Float)

/** What a caption looks like at one moment. Two equal states need not be drawn twice. */
data class CueState(val opacity: Float, val scale: Float, val rise: Float, val words: List<WordState>, val box: Triple<Int, Int, Float>?, val down: Float = 0f)

class Shown(val cue: Cue, val style: Style, val state: CueState)

/** Draws captions. The preview and the saved video both use this one painter. */
class CaptionPainter(private val fonts: Fonts, private val most: Int = 48) {
    class WordBox(val path: Path, val rect: RectF, val ink: RectF)
    class Layout(val words: List<WordBox>, val rect: RectF, val em: Float) { var shadow: Bitmap? = null; val shadowAt = RectF() }

    private val cache = object : LinkedHashMap<List<Any>, Layout>(64, 0.75f, true) { override fun removeEldestEntry(e: Map.Entry<List<Any>, Layout>) = size > most }

    // --- layout
    @Synchronized
    fun layout(cue: Cue, s: Style, w: Int, h: Int): Layout = cache.getOrPut(listOf(cue.words.map { it.text to it.br }, w, h,
        s.copy(color = "", activeColor = "", sungColor = "", x = 0.0, y = 0.0, boxColor = "", wordBoxColor = "", outlineColor = "", box = false))) { build(cue, s, w, h) }

    private fun build(cue: Cue, s: Style, w: Int, h: Int): Layout {
        val em = max(4.0, s.size / 100 * min(w, h)).toFloat()
        val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.SUBPIXEL_TEXT_FLAG or Paint.LINEAR_TEXT_FLAG).apply {
            typeface = fonts.face(s.font, s.weight, s.italic); textSize = 1000f; letterSpacing = (s.letterSpacing / 100).toFloat(); if (s.italic) textSkewX = -0.21f }
        val k = em / 1000
        val texts = cue.words.map { x -> when (s.case) { "upper" -> x.text.uppercase(); "lower" -> x.text.lowercase(); "title" -> x.text.replaceFirstChar { it.uppercase() }; else -> x.text } }
        val widths = FloatArray(texts.size) { paint.measureText(texts[it]) * k }
        val space = paint.measureText(" ") * k
        val lines = wrap(widths, cue.words.map { it.br }, space, (s.width * w).toFloat())
        val step = em * s.lineHeight.toFloat()
        val fm = paint.fontMetrics; val cap = (-fm.ascent - fm.descent) / 2 * k
        val wide = lines.map { l -> l.sumOf { widths[it].toDouble() }.toFloat() + space * (l.size - 1) }
        val block = wide.max(); val top = -step * lines.size / 2
        val boxes = mutableListOf<WordBox>()
        val m = android.graphics.Matrix()
        lines.forEachIndexed { n, line ->
            var x = when (s.align) { "left" -> -block / 2; "right" -> block / 2 - wide[n]; else -> -wide[n] / 2 }
            for (i in line) {
                val path = Path(); paint.getTextPath(texts[i], 0, texts[i].length, 0f, 0f, path)
                m.setScale(k, k); m.postTranslate(x, top + step * (n + 0.5f) + cap); path.transform(m); path.fillType = Path.FillType.WINDING
                boxes += WordBox(path, RectF(x, top + step * n, x + widths[i], top + step * (n + 1)), RectF().also { path.computeBounds(it, true); it.inset(-2f, -2f) })
                x += widths[i] + space
            }
        }
        val out = Layout(boxes, RectF(-block / 2, top, block / 2, top + step * lines.size), em)
        if (Color.alpha(colour(s.shadowColor)) > 0 && (s.shadow > 0 || s.shadowBlur > 0) && s.karaoke != "reveal") shadow(out, s)
        return out
    }

    /** One soft shadow for the whole caption, drawn small when it is very soft. */
    private fun shadow(lay: Layout, s: Style) {
        val blur = (s.shadowBlur / 100).toFloat() * lay.em
        val pad = blur * 3 + lay.em * (0.3f + (s.outline / 50).toFloat())
        val area = RectF(lay.rect).apply { inset(-pad, -pad) }
        val small = max(1f, blur / 3)
        val b = Bitmap.createBitmap(max(1, (area.width() / small).roundToInt()), max(1, (area.height() / small).roundToInt()), Bitmap.Config.ALPHA_8)
        val c = Canvas(b)
        c.scale(b.width / area.width(), b.height / area.height()); c.translate(-area.left, -area.top)
        val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.BLACK; style = Paint.Style.FILL; if (s.outline > 0) { style = Paint.Style.FILL_AND_STROKE; strokeWidth = (s.outline / 100 * lay.em * 2).toFloat(); strokeJoin = Paint.Join.ROUND }
            if (blur > 0) maskFilter = BlurMaskFilter(blur * 1.1f, BlurMaskFilter.Blur.NORMAL) }
        for (w in lay.words) c.drawPath(w.path, p)
        lay.shadow = b
        lay.shadowAt.set(area); lay.shadowAt.offset(0f, (s.shadow / 100).toFloat() * lay.em)
    }

    // --- what is on screen
    /** Every caption to paint at [t]. */
    fun scene(p: Project, t: Double, w: Int, h: Int): List<Shown> {
        if (p.style.lines != "scroll") return p.cuesAt(t).map { c -> val s = p.style.merged(c.style); Shown(c, s, state(c, s, t)) }
        val cues = p.cues
        val (at, seen) = scrollAt(cues, t)
        if (seen <= 0) return emptyList()
        val around = p.style.around; val dim = p.style.dim / 100; val i = at.toInt()
        val first = max(0, i - around - 1); val last = min(cues.size - 1, i + around + 2)
        val styles = (first..last).associateWith { inScroll(p.style.merged(cues[it].style)) }
        val places = places(cues, styles, first, last, w, h)
        val middle = places.getValue(i) + if (i < last) (places.getValue(i + 1) - places.getValue(i)) * (at - i).toFloat() else 0f
        return (first..last).mapNotNull { k ->
            val far = abs(k - at)
            var shown = if (far <= 1) 1 - (1 - dim) * far else dim * max(0.0, 1 - max(0.0, far - around))
            if (around == 0) shown = max(0.0, 1 - far)
            if (shown <= 0.004) return@mapNotNull null
            val st = state(cues[k], styles.getValue(k), t)
            Shown(cues[k], styles.getValue(k), st.copy(opacity = r3(shown * seen), scale = r3(1 - 0.14 * min(1.0, far)), rise = 0f,
                box = st.box.takeIf { t < cues[k].end + 0.1 }, down = ((places.getValue(k) - middle) * 2).roundToInt() / 2f))
        }
    }

    private fun inScroll(s: Style) = s.copy(enter = "none", leave = "none", karaoke = if (s.karaoke == "reveal") "word" else s.karaoke)

    private fun places(cues: List<Cue>, styles: Map<Int, Style>, first: Int, last: Int, w: Int, h: Int): Map<Int, Float> {
        val out = HashMap<Int, Float>(); var y = 0f; var before = 0f
        for (k in first..last) {
            val lay = layout(cues[k], styles.getValue(k), w, h); val half = lay.rect.height() / 2 + lay.em * 0.18f
            if (k > first) y += before + half
            out[k] = y; before = half
        }
        return out
    }

    // --- geometry
    fun blockRect(c: Cue, s: Style, w: Int, h: Int) = RectF(layout(c, s, w, h).rect).apply { offset((s.x * w).toFloat(), (s.y * h).toFloat()) }

    // --- painting
    fun paint(c: Canvas, one: Shown, w: Int, h: Int) {
        val st = one.state; val s = one.style
        if (st.opacity <= 0) return
        val lay = layout(one.cue, s, w, h); val em = lay.em
        val p = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        fun ink(colour: Int, share: Float) { p.color = colour; p.alpha = (Color.alpha(colour) * share).roundToInt().coerceIn(0, 255) }
        c.save()
        c.translate((s.x * w).toFloat(), (s.y * h).toFloat() + st.rise * em + st.down); c.scale(st.scale, st.scale)
        if (s.box) {
            val pad = (s.boxPad / 100).toFloat() * em; val rad = (s.boxRadius / 100).toFloat() * em
            ink(colour(s.boxColor), st.opacity)
            c.drawRoundRect(lay.rect.left - pad, lay.rect.top - pad / 2, lay.rect.right + pad, lay.rect.bottom + pad / 2, rad, rad, p)
        }
        lay.shadow?.let { ink(colour(s.shadowColor), st.opacity); c.drawBitmap(it, null, lay.shadowAt, p) }
        st.box?.let { (a, b, k) ->
            val rb = lay.words[b].rect; val ra = lay.words[a].rect.takeIf { abs(it.top - rb.top) <= 1 } ?: rb        // a new line: appear there, do not fly across
            val x = ra.left + (rb.left - ra.left) * k; val wide = ra.width() + (rb.width() - ra.width()) * k; val tall = min(rb.height(), em * 1.2f); val pad = 0.16f * em
            ink(colour(s.wordBoxColor), st.opacity)
            c.drawRoundRect(x - pad, rb.centerY() - tall / 2, x + wide + pad, rb.centerY() + tall / 2, 0.2f * em, 0.2f * em, p)
        }
        for (outline in booleanArrayOf(true, false)) {          // all outlines first, so none covers a letter
            if (outline && s.outline <= 0) continue
            lay.words.forEachIndexed { i, box ->
                val ws = st.words[i]
                if (ws.opacity <= 0) return@forEachIndexed
                val seen = st.opacity * ws.opacity
                c.save()
                if (ws.scale != 1f) c.scale(ws.scale, ws.scale, box.rect.centerX(), box.rect.centerY())
                if (outline) {
                    p.style = Paint.Style.STROKE; p.strokeWidth = (s.outline / 100 * em * 2).toFloat(); p.strokeJoin = Paint.Join.ROUND; p.strokeCap = Paint.Cap.ROUND
                    ink(colour(s.outlineColor), seen); c.drawPath(box.path, p); p.style = Paint.Style.FILL
                } else if (s.karaoke == "fill") {
                    val sung = mix(colour(s.activeColor), colour(s.sungColor), ws.done)
                    if (ws.fill <= 0 || ws.fill >= 1) { ink(if (ws.fill >= 1) sung else colour(s.color), seen); c.drawPath(box.path, p) }
                    else {
                        val x = box.ink.left + box.ink.width() * ws.fill
                        c.save(); c.clipRect(x, box.ink.top, box.ink.right, box.ink.bottom); ink(colour(s.color), seen); c.drawPath(box.path, p); c.restore()
                        c.save(); c.clipRect(box.ink.left, box.ink.top, x, box.ink.bottom); ink(sung, seen); c.drawPath(box.path, p); c.restore()
                    }
                } else { ink(mix(mix(colour(s.color), colour(s.activeColor), ws.phase), colour(s.sungColor), ws.done), seen); c.drawPath(box.path, p) }
                c.restore()
            }
        }
        c.restore()
    }

    companion object {
        private const val FADE = 0.08       // seconds for a word's colour to change
        private const val SCROLL = 0.45     // seconds for the lines to move up by one
        private const val PAUSE = 7.0       // with a longer break in the singing, the lines leave the screen
        private const val LEAD = 2.5        // and come back this long before it goes on

        fun colour(s: String): Int = try { Color.parseColor(s) } catch (_: IllegalArgumentException) { Color.WHITE }
        private fun r3(x: Double) = (Math.rint(x * 1000) / 1000).toFloat()
        private fun ease(x: Double): Double { val v = 1 - x.coerceIn(0.0, 1.0); return 1 - v * v * v }
        private fun glide(x: Double): Double { val v = x.coerceIn(0.0, 1.0); return v * v * (3 - 2 * v) }

        fun mix(a: Int, b: Int, k: Float): Int {
            if (k <= 0 || a == b) return a
            if (k >= 1) return b
            fun m(x: Int, y: Int) = (x + (y - x) * k).roundToInt()
            return Color.argb(m(Color.alpha(a), Color.alpha(b)), m(Color.red(a), Color.red(b)), m(Color.green(a), Color.green(b)), m(Color.blue(a), Color.blue(b)))
        }

        /** Where a scroll of lyrics is: which line is in the middle, as a number that slides, and how visible it all is. */
        fun scrollAt(cues: List<Cue>, t: Double): Pair<Double, Double> {
            if (cues.isEmpty()) return 0.0 to 0.0
            val i = max(0, cues.indexOfLast { it.start <= t })
            val seen = if (i == 0) ((t - cues[0].start + LEAD) / 0.5).coerceIn(0.0, 1.0) else 1.0
            val here = cues[i]
            if (i + 1 == cues.size) return i.toDouble() to if (t > here.end + 1) min(seen, max(0.0, 1 - (t - here.end - 1) / 0.5)) else seen
            val after = cues[i + 1]
            if (after.start - here.end > PAUSE) {       // out, on to the next line unseen, and back in
                if (t < after.start - LEAD - 0.5) return i.toDouble() to min(seen, (1 - (t - here.end - 1) / 0.5).coerceIn(0.0, 1.0))
                return i + 1.0 to ((t - after.start + LEAD) / 0.5).coerceIn(0.0, 1.0)
            }
            val move = min(SCROLL, (after.start - here.start) * 0.6)
            val k = if (move > 0) (t - after.start + move) / move else 0.0
            return i + (if (k > 0) glide(k) else 0.0) to seen
        }

        fun state(c: Cue, s: Style, t: Double): CueState {
            val span = min(s.anim, (c.end - c.start) / 2)
            val into = if (span > 0) ease((t - c.start) / span) else 1.0; val left = if (span > 0) ease((c.end - t) / span) else 1.0
            var opacity = if (s.enter != "none") into else 1.0
            if (s.leave == "fade") opacity = min(opacity, left)
            var box: Triple<Int, Int, Float>? = null
            val words = c.words.mapIndexed { i, w ->
                if (s.karaoke == "none") return@mapIndexed WordState(0f, 0f, 0f, 1f, 1f)
                val phase = ((t - w.start) / FADE + 0.5).coerceIn(0.0, 1.0); val done = ((t - w.end) / FADE + 0.5).coerceIn(0.0, 1.0)
                val fill = ((t - w.start) / max(0.01, w.end - w.start)).coerceIn(0.0, 1.0)
                val grow = if (s.karaoke == "pop") 1 + 0.16 * (if (t >= w.start) ease((t - w.start) / 0.12) else 0.0) * (1 - ease((t - w.end) / 0.15)) else 1.0
                if (s.karaoke == "box" && t >= w.start - FADE / 2) box = Triple(max(0, i - 1), i, if (i > 0) r3(ease((t - w.start + FADE / 2) / 0.12)) else 1f)
                WordState(r3(phase), r3(done), if (s.karaoke == "fill") r3(fill) else 0f, if (s.karaoke == "reveal") r3(phase) else 1f, r3(grow))
            }
            return CueState(r3(opacity), r3(if (s.enter == "pop") 0.8 + 0.2 * into else 1.0), r3(if (s.enter == "rise") (1 - into) * 0.5 else 0.0), words, box)
        }

        /** As few lines as possible, then balanced so that they come out similar in length. */
        fun wrap(widths: FloatArray, breaks: List<Boolean>, space: Float, limit: Float): List<List<Int>> {
            fun fill(idx: List<Int>, cap: Float): List<List<Int>> {
                val out = mutableListOf<List<Int>>(); var cur = mutableListOf<Int>(); var used = 0f
                for (i in idx) {
                    if (cur.isNotEmpty() && used + space + widths[i] > cap) { out += cur; cur = mutableListOf(); used = 0f }
                    used += widths[i] + if (cur.isEmpty()) 0f else space
                    cur += i
                }
                return out + listOf(cur)
            }
            val lines = mutableListOf<List<Int>>(); var para = mutableListOf<Int>()
            for (i in widths.indices) {
                para += i
                if (!breaks[i] && i != widths.size - 1) continue
                var best = fill(para, limit)
                if (best.size > 1) {
                    var lo = para.maxOf { widths[it] }; var hi = limit
                    repeat(12) { val mid = (lo + hi) / 2; val trial = fill(para, mid); if (trial.size <= best.size) { hi = mid; best = trial } else lo = mid }
                }
                lines += best; para = mutableListOf()
            }
            return lines
        }
    }
}
