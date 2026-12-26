package app.varikal.ui

import androidx.compose.foundation.AndroidEmbeddedExternalSurface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlin.math.abs

val TABS = linkedMapOf("Words" to "text", "Look" to "palette", "Motion" to "motion", "Clips" to "film", "Sound" to "wave", "Colour" to "sun", "Shape" to "mobile")

/** The player's time, followed closely while it plays and lazily while it does not. */
@Composable
fun rememberTime(s: Studio): State<Double> {
    val t = remember { mutableDoubleStateOf(s.player.position) }
    LaunchedEffect(s) { while (true) { if (s.player.playing) withFrameNanos { } else delay(40); t.doubleValue = s.player.position } }
    return t
}
@Composable
fun rememberPlaying(s: Studio): State<Boolean> { val on = remember { mutableStateOf(s.player.playing) }; LaunchedEffect(s) { while (true) { on.value = s.player.playing; delay(60) } }; return on }

@Composable
fun Editor(s: Studio) {
    val time = rememberTime(s); val zoom = remember { Zoom() }; var full by remember { mutableStateOf(false) }
    if (full) { Box(Modifier.fillMaxSize().background(Color.Black)) { Preview(s, time, Modifier.fillMaxSize(), bare = true)
        Row(Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(12.dp), Arrangement.spacedBy(12.dp)) { val on by rememberPlaying(s); Round(if (on) "pause" else "play", if (on) "Pause" else "Play") { toggle(s) }; Round("close", "Close full screen") { full = false } } }
        androidx.activity.compose.BackHandler { full = false }; return }
    // The keyboard must not change which layout is used: the box being typed in would vanish. It gets most of the room instead.
    @OptIn(ExperimentalLayoutApi::class) val typing = WindowInsets.isImeVisible && s.tab.isNotEmpty()
    BoxWithConstraints(Modifier.fillMaxSize().page().windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.displayCutout))) {
        val wide = maxWidth > maxHeight * 1.05f && maxWidth >= 560.dp; val short = maxHeight < 520.dp; val high = maxHeight; val narrow = maxWidth < 360.dp; val dock = s.guide != null && high >= 700.dp
        if (!wide) Column(Modifier.fillMaxSize().imePadding()) {
            Top(s, narrow)
            if (dock) Step(s, Modifier.padding(horizontal = 14.dp).padding(bottom = 8.dp))
            Preview(s, time, (if (typing) Modifier.height(72.dp) else Modifier.weight(1f)).fillMaxWidth().padding(horizontal = 14.dp))
            if (!typing) Transport(s, time, narrow) { full = true }
            if (s.tapping != null) TapPad(s)
            else if (s.tab.isEmpty()) { Timeline(s, zoom, { time.value }, Modifier.fillMaxWidth().padding(horizontal = 10.dp).height((high * .27f).coerceIn(150.dp, 330.dp))); Tools(s, zoom) }
            else {
                var share by remember { mutableFloatStateOf(s.prefs.getFloat("panel", .44f)) }
                Box(Modifier.fillMaxWidth().height(20.dp).semantics { contentDescription = "Drag to make the panel larger or smaller" }.pointerInput(high) { detectVerticalDragGestures(onDragEnd = { s.prefs.edit().putFloat("panel", share).apply() }) { c, dy -> c.consume(); share = (share - dy / high.toPx()).coerceIn(.25f, .66f) } }, Alignment.Center) {
                    Box(Modifier.size(44.dp, 5.dp).clip(RoundedCornerShape(3.dp)).background(look.faint)) }
                Panel(s, time, if (typing) Modifier.fillMaxWidth().weight(1f) else Modifier.fillMaxWidth().height(high * if (dock) share.coerceAtMost(.34f) else share))
            }
            if (!typing) Tabs(s, narrow = narrow)
        } else Row(Modifier.fillMaxSize().imePadding()) {
            Column(Modifier.weight(1f).fillMaxHeight()) {
                Top(s, false)
                if (dock) Step(s, Modifier.align(Alignment.CenterHorizontally).padding(horizontal = 14.dp).padding(bottom = 8.dp))
                Preview(s, time, Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp))
                if (!typing) Transport(s, time) { full = true }
                if (!short && !typing) { if (s.tapping != null) TapPad(s) else { Timeline(s, zoom, { time.value }, Modifier.fillMaxWidth().padding(horizontal = 10.dp).height(high * .3f)); Tools(s, zoom) } }
            }
            val side = if (short) Modifier.weight(1f) else Modifier.width((this@BoxWithConstraints.maxWidth * .34f).coerceIn(330.dp, 440.dp))
            if (short || s.tab.isNotEmpty()) Column(side.fillMaxHeight()) {
                if (short && s.tapping != null) TapPad(s) else if (s.tab.isNotEmpty()) Panel(s, time, Modifier.fillMaxSize())
                else { Timeline(s, zoom, { time.value }, Modifier.fillMaxWidth().weight(1f).padding(8.dp)); Tools(s, zoom) }
            }
            if (!typing) Tabs(s, true, low = short)
        }
        if (!dock) Step(s, Modifier.align(if (wide) Alignment.TopStart else Alignment.TopCenter).padding(top = 58.dp, start = 12.dp, end = 12.dp).fillMaxWidth(if (wide) .45f else 1f), over = true)
    }
    androidx.activity.compose.BackHandler { when { s.tapping != null -> s.tapDone(); s.guide != null -> s.guide = null; s.tab.isNotEmpty() -> s.tab = ""; s.selected.isNotEmpty() || s.clip.isNotEmpty() -> { s.select(emptySet()); s.choose("") }; else -> leave(s) } }
}

fun leave(s: Studio) { s.close(); s.guide = null; s.place = Place.HOME }
fun toggle(s: Studio) { if (s.player.playing) s.player.pause() else if (s.ready) s.player.play() else s.say("The sound is still being prepared.") ; s.view.refresh() }

// --- the bar on top
@Composable
private fun Top(s: Studio, narrow: Boolean) {
    var more by remember { mutableStateOf(false) }; var naming by remember { mutableStateOf(false) }; var files by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().padding(start = 6.dp, end = 10.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Round("back", "Back to projects", flat = true) { leave(s) }
        Ellipsis(s.name, Modifier.weight(1f).clickable(onClickLabel = "rename") { naming = true }.padding(vertical = 12.dp))
        Round("undo", "Undo", flat = true, enabled = s.canUndo && s.tapping == null) { s.undo() }; Round("redo", "Redo", flat = true, enabled = s.canRedo && s.tapping == null) { s.redo() }
        Box { Round("more", "More", flat = true) { more = true }
            DropdownMenu(more, { more = false }, shape = RoundedCornerShape(16.dp), containerColor = look.float) {
                for ((text, icon, act) in listOf<Triple<String, String, () -> Unit>>(Triple("Rename", "text") { naming = true }, Triple("Lyrics files", "save") { files = true }, Triple("Help", "help") { s.player.pause(); s.place = Place.HELP }))
                    DropdownMenuItem({ Text(text) }, { more = false; act() }, leadingIcon = { Icon(icon, 20.dp, look.text) }) } }
        val save = { if (s.project.shots.isEmpty()) s.say("Add a photo or video first, under Clips. A song on its own has no picture to save.") else { s.player.pause(); s.flush(); s.place = Place.PUBLISH } }
        if (narrow) Round("share", "Save the video or get it ready to post", main = true, size = 46.dp) { save() } else Press("Save", Modifier.padding(start = 4.dp), "share", main = true, tip = "Save the video or get it ready to post") { save() }
    }
    if (naming) { var t by remember { mutableStateOf(s.name) }; Sheet("Name of the project", { naming = false }) { Field(t, "Name", done = { s.rename(t); naming = false }) { t = it }; Press("Keep this name", Modifier.fillMaxWidth(), main = true) { s.rename(t); naming = false } } }
    if (files) FilesSheet(s) { files = false }
}

// --- the picture
@Composable
fun Preview(s: Studio, time: State<Double>, modifier: Modifier, bare: Boolean = false) {
    s.rev; val (w, h) = s.project.canvas(s.info).let { if (it.first > 0) it else 1080 to 1080 }; val l = look
    val painter = remember(s.fonts) { s.painter }; var guide by remember { mutableStateOf(false to false) }; var editing by remember { mutableStateOf<String?>(null) }
    BoxWithConstraints(modifier, Alignment.Center) {
        val fit = if (maxWidth.value * h > maxHeight.value * w) Modifier.fillMaxHeight(if (bare) 1f else .97f).aspectRatio(w.toFloat() / h, true) else Modifier.fillMaxWidth(if (bare) 1f else .97f).aspectRatio(w.toFloat() / h)
        Box((if (bare) fit else fit.raised(14.dp, 5.dp, Color.Black, Color.Black)).semantics { contentDescription = "The video. " + s.project.cuesAt(time.value).joinToString { it.text } }) {
            AndroidEmbeddedExternalSurface(Modifier.fillMaxSize(), isOpaque = true) { onSurface { surface, _, _ -> s.view.surface(surface); surface.onChanged { _, _ -> s.view.refresh() }; surface.onDestroyed { s.view.surface(null) } } }
            if (s.project.shots.isEmpty() && s.project.cues.isEmpty()) Text("A song without a picture.\nAdd a photo or video under Clips.", Modifier.align(Alignment.Center).padding(16.dp), color = Color.White, textAlign = TextAlign.Center)
            if (s.project.shots.isNotEmpty()) s.unseen?.let { Text(it, Modifier.align(Alignment.Center).padding(12.dp), color = Color.White, fontSize = 13.sp, textAlign = TextAlign.Center) }
            Canvas(Modifier.fillMaxSize().pointerInput(s.folder, painter) {
                // The words can be moved right in the picture. Two fingers change their size.
                var lastTap = 0L
                awaitEachGesture {
                    val d = awaitFirstDown(); val t = s.player.position; val pw = size.width; val ph = size.height
                    fun hit() = s.project.cuesAt(t).ifEmpty { if (s.project.style.lines == "scroll") s.project.cues.lastOrNull { it.start <= t }?.let { listOf(it) }.orEmpty() else emptyList() }.lastOrNull { c -> val r = painter.blockRect(c, s.project.style.merged(c.style), pw, ph); r.inset(-24.dp.toPx(), -20.dp.toPx()); r.contains(d.position.x, d.position.y) }
                    val on = if (s.tapping != null) null else hit(); val st = on?.let { s.project.style.merged(it.style) }; var mode = ""; var k = 1f; val alone = on != null && (s.onlySelected || on.style.containsKey("x") || on.style.containsKey("y"))
                    while (true) { val e = awaitPointerEvent()
                        val c = e.changes.firstOrNull { it.id == d.id } ?: e.changes.first(); val by = c.position - d.position
                        if (on != null && st != null) {
                            fun put(values: Map<String, Double>) = s.live { p -> if (alone) p.cue(on.id)?.let { q -> q.style = kotlinx.serialization.json.JsonObject(q.style + values.mapValues { json(it.value) }) } else p.style = p.style.with(values) }
                            if (e.changes.count { it.pressed } >= 2) { if (mode.isEmpty()) { mode = "size"; s.begin("Caption size") }; if (mode == "size") { k *= e.calculateZoom(); put(mapOf("size" to (st.size * k).coerceIn(2.0, 25.0))); e.changes.forEach { it.consume() } } }
                            else if (mode.isEmpty() && by.getDistance() > viewConfiguration.touchSlop && c.pressed) { mode = "move"; s.begin("Place caption") }
                            if (mode == "move" && c.pressed) { c.consume(); var x = st.x + by.x / pw; var y = st.y + by.y / ph; val gx = abs(x - .5) < .015; val gy = abs(y - .5) < .012; if (gx) x = .5; if (gy) y = .5; guide = gx to gy; put(mapOf("x" to x.coerceIn(0.0, 1.0), "y" to y.coerceIn(0.0, 1.0))) }
                        }
                        if (e.changes.none { it.pressed }) { guide = false to false
                            if (mode.isNotEmpty()) s.finish() else if (by.getDistance() < viewConfiguration.touchSlop) { if (on != null) { if (c.uptimeMillis - lastTap < 320) editing = on.id else s.select(setOf(on.id)); lastTap = c.uptimeMillis } else if (s.tapping == null) toggle(s) }
                            break }
                    } }
            }) {
                if (guide.first) drawLine(l.check, Offset(size.width / 2, 0f), Offset(size.width / 2, size.height), 2f); if (guide.second) drawLine(l.check, Offset(0f, size.height / 2), Offset(size.width, size.height / 2), 2f)
                if (!bare) for (c in s.project.cuesAt(time.value)) if (c.id in s.selected) { val r = painter.blockRect(c, s.project.style.merged(c.style), size.width.toInt(), size.height.toInt()); drawRoundRect(l.accent, Offset(r.left - 10, r.top - 8), Size(r.width() + 20, r.height() + 16), CornerRadius(14f), Stroke(3f)) }
            }
        }
    }
    editing?.let { id -> EditCue(s, id) { editing = null } }
}

@Composable
fun EditCue(s: Studio, id: String, close: () -> Unit) {
    val c = s.project.cue(id) ?: return close(); var t by remember(id) { mutableStateOf(c.text) }
    Sheet("Words of this caption", close) {
        c.words.joinToString(" ") { it.native }.trim().let { if (it.isNotEmpty()) Note(it) }
        Field(t, "Words", lines = 2) { t = it }; Note("A new line here starts a new line on screen. Words you keep also keep their times.")
        Press("Done", Modifier.fillMaxWidth(), main = true) { s.text(id, t); close() }
    }
}

// --- play, pause and where we are
@Composable
private fun Transport(s: Studio, time: State<Double>, narrow: Boolean = false, full: () -> Unit) {
    val on by rememberPlaying(s)
    BoxWithConstraints(Modifier.fillMaxWidth()) { val tight = narrow || maxWidth < 350.dp * androidx.compose.ui.platform.LocalDensity.current.fontScale        // no room for the length too
    Row(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 2.dp), Arrangement.Center, Alignment.CenterVertically) {
        // Digits of one width, so nothing shakes while the time runs.
        Text(if (tight) clock(time.value) else "${clock(time.value)} / ${clock(s.length)}", Modifier.weight(1f).padding(start = 8.dp), style = TextStyle(fontFamily = Type.family, fontSize = 13.sp, color = look.muted, fontWeight = FontWeight.SemiBold, fontFeatureSettings = "tnum"), maxLines = 1)
        Round("prev", "Caption before", flat = true) { step(s, -1) }
        Round(if (on) "pause" else "play", if (on) "Pause" else "Play", size = 60.dp, main = true) { toggle(s) }
        Round("next", "Next caption", flat = true) { step(s, 1) }
        Row(Modifier.weight(1f), Arrangement.End, Alignment.CenterVertically) {
            if (!s.ready) Column(Modifier.width(60.dp)) { Text("Sound", fontSize = 11.sp, color = look.muted); Bar(s.cooking) }
            Round("full", "See it full screen", flat = true) { s.player.pause(); full() } }
    } }
}

// --- the tools below the timeline
@Composable
private fun Tools(s: Studio, zoom: Zoom) {
    s.rev; var edit by remember { mutableStateOf<String?>(null) }; val cue = s.selected.isNotEmpty(); val clip = s.clip.isNotEmpty()
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp, vertical = 2.dp), Arrangement.spacedBy(2.dp)) {
        if (cue) {
            Tool("text", "Edit", "Correct the words of this caption") { edit = s.selected.first() }
            Tool("split", "Split", "Split the caption at the playhead") { s.splitCue() }; Tool("merge", "Join", "Join this caption with the next one") { s.mergeCues() }
            Tool("trash", "Delete", "Delete the chosen caption") { s.delete() }
        } else {
            Tool("cut", "Cut", "Cut the video and its sound at the playhead. With a sound chosen, only that sound") { s.cut() }
            if (clip) { Tool("trash", "Delete", "Take the chosen clip out. What follows moves up, with its captions") { s.delete() }; Tool("copy", "Double", "Put a copy of the chosen clip after it") { s.duplicate() } }
            Tool("trim_start", "Trim start", "Remove what comes before the playhead from this clip") { s.trim("start") }; Tool("trim_end", "Trim end", "Remove what comes after the playhead from this clip") { s.trim("end") }
            if (clip) Tool("speed", "Clip", "Speed and fades of the chosen clip") { s.tab = "Clips" }
        }
        Tool("add", "Caption", "Add a caption at the playhead") { s.addCue() }
        Tool("tap", "Tap along", "Play the song and tap at every word to time it by hand") { s.tapAlong() }
        Tool("left", "From here", "Mark where a part begins", on = s.marks.first != null) { s.mark(true) }; Tool("right", "To here", "Mark where a part ends", on = s.marks.second != null) { s.mark(false) }
        if (s.marked != null) { Tool("cut_out", "Cut out", "Remove the marked part") { s.cutMarked(false) }; Tool("film", "Keep only", "Remove everything but the marked part") { s.cutMarked(true) }; Tool("close", "Unmark") { s.marks = null to null } }
        Tool("ripple", "Push rest", "When you move or resize something, everything after it moves along", on = s.ripple) { s.ripple(!s.ripple) }
        Tool("link", "Linked", "Picture and sound move together. Turn off to move one alone", on = s.project.linked) { s.linked(!s.project.linked) }
        Tool("magnet", "Snap", "Things you drag stop at the playhead and at their neighbours", on = s.snap) { s.snap(!s.snap) }
        Tool("merge", "Close gaps", "Moves the clips up so no black remains between them") { s.closeGaps() }
        Tool("zoom_out", "Wider") { zoom.pps = (zoom.pps / 1.5f).coerceAtLeast(4f) }; Tool("zoom_in", "Closer") { zoom.pps = (zoom.pps * 1.5f).coerceAtMost(900f) }
    }
    edit?.let { id -> EditCue(s, id) { edit = null } }
}

@Composable
private fun TapPad(s: Studio) {
    val g = s.tapping ?: return; val (id, i) = g.queue.getOrNull(g.at) ?: return; val c = s.project.cue(id) ?: return; val l = look
    Column(Modifier.fillMaxWidth().padding(14.dp), Arrangement.spacedBy(10.dp), Alignment.CenterHorizontally) {
        Text(androidx.compose.ui.text.buildAnnotatedString { c.words.forEachIndexed { k, w -> pushStyle(androidx.compose.ui.text.SpanStyle(if (g.whole || k == i) l.accent else if (k < i) l.muted else l.text)); append(w.text + " "); pop() } }, fontSize = 20.sp, lineHeight = 28.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
        Box(Modifier.fillMaxWidth().height(132.dp).lit(Hue.VIOLET, 26.dp, 6.dp).pointerInput(Unit) { awaitEachGesture { awaitFirstDown().consume(); s.tap() } }.semantics { contentDescription = "Tap as each word begins" }, Alignment.Center) { Text("Tap here as each ${if (g.whole) "caption" else "word"} begins", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 17.sp) }
        Row(verticalAlignment = Alignment.CenterVertically) { Tick("Once per caption", g.whole, Modifier.weight(1f)) { g.whole = it }; Spacer(Modifier.width(12.dp)); Press("Finish") { s.tapDone() } }
    }
}

// --- the pages
@Composable
private fun Tabs(s: Studio, side: Boolean = false, narrow: Boolean = false, low: Boolean = false) {
    if (s.tapping != null) return
    @Composable fun one(name: String, icon: String, on: Boolean, m: Modifier, act: () -> Unit) { val c = if (on) look.accent else look.muted
        Column(m.then(if (on) Modifier.inset(16.dp) else Modifier.clip(RoundedCornerShape(16.dp))).selectable(on, role = Role.Tab) { act() }.heightIn(min = if (low) 46.dp else 54.dp).padding(horizontal = 1.dp, vertical = if (low) 2.dp else 7.dp), Arrangement.Center, Alignment.CenterHorizontally) { Icon(icon, 22.dp, c); Text(name, Modifier.padding(top = 3.dp), color = if (on) look.accent else look.text, fontSize = 11.5.sp, maxLines = 1, fontWeight = FontWeight.SemiBold) } }
    @Composable fun all(m: Modifier) { for ((n, i) in TABS) one(n, i, s.tab == n, m) { s.tab = if (s.tab == n) "" else n }; one("Sing", "mic", false, m) { sing(s) } }
    if (side) Column(Modifier.fillMaxHeight().verticalScroll(rememberScrollState()).padding(6.dp), Arrangement.spacedBy(if (low) 0.dp else 2.dp, Alignment.CenterVertically)) { all(Modifier.widthIn(min = 60.dp)) }
    else { val tight = narrow || androidx.compose.ui.platform.LocalDensity.current.fontScale > 1.15f; val roll = rememberScrollState()
        if (tight) LaunchedEffect(s.tab, roll.maxValue) { val i = TABS.keys.indexOf(s.tab); if (i >= 0) roll.animateScrollTo(roll.maxValue * i / (TABS.size - 1)) }
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 5.dp).raised(20.dp, 5.dp).then(if (tight) Modifier.horizontalScroll(roll) else Modifier).padding(4.dp)) { all(if (tight) Modifier.widthIn(min = 60.dp) else Modifier.weight(1f)) } }
}
fun sing(s: Studio) { s.player.pause(); s.place = Place.SING }

@Composable
private fun Panel(s: Studio, time: State<Double>, modifier: Modifier) {
    val at = rememberSaveableStates()
    Column(modifier.padding(horizontal = 10.dp).padding(bottom = 4.dp).raised(22.dp, 5.dp, look.cardTop, look.cardBottom)) {
        Row(Modifier.fillMaxWidth().padding(start = 18.dp, end = 6.dp, top = 2.dp), verticalAlignment = Alignment.CenterVertically) { Title(s.tab, Modifier.weight(1f), 17.sp); Round("down", "Close ${s.tab}", flat = true) { s.tab = "" } }
        at.SaveableStateProvider(s.tab) { Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp).padding(bottom = 18.dp), Arrangement.spacedBy(8.dp)) {
            when (s.tab) { "Words" -> Words(s, time); "Look" -> Looks(s); "Motion" -> Motion(s); "Clips" -> Clips(s); "Sound" -> Sounded(s); "Colour" -> Coloured(s, time); "Shape" -> Shaped(s) } } }
    }
}
@Composable private fun rememberSaveableStates() = androidx.compose.runtime.saveable.rememberSaveableStateHolder()
