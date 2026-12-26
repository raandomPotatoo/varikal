package app.varikal.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.varikal.audio.Fft
import app.varikal.core.*
import app.varikal.render.CaptionPainter
import app.varikal.speech.Listener
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.util.Locale
import kotlin.math.abs
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

// ---------------------------------------------------------------- words
@Composable
fun Words(s: Studio, time: State<Double>) {
    s.rev; val p = s.project; var page by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(if (p.cues.isEmpty()) "add" else "list") }
    Segments(linkedMapOf("add" to "Add lyrics", "list" to "Captions (${p.cues.size})"), page) { page = it }
    if (page == "add") AddWords(s) else Captions(s, time)
}

@Composable
private fun AddWords(s: Studio) {
    val p = s.project; var partial by remember { mutableStateOf(false) }; var first by remember { mutableStateOf(s.prefs.getBoolean("first", false)) }
    val open = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { it?.let(s::readLyrics) }
    Head("If you have the lyrics")
    Field(p.lyrics, "Lyrics", hint = "Type or paste the lyrics here, in English letters or the original script. Each line becomes a caption.", lines = 5) { s.lyrics(it) }
    val c = LocalContext.current; val focus = androidx.compose.ui.platform.LocalFocusManager.current
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Press("Paste", Modifier.weight(1f), "copy", tip = "Puts in the text you copied elsewhere") { focus.clearFocus()
            val text = c.getSystemService(android.content.ClipboardManager::class.java).primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(c)?.toString().orEmpty()
            if (text.isBlank()) s.say("There is nothing to paste. Copy the lyrics in another app first.") else s.lyrics(if (p.lyrics.isBlank()) text else p.lyrics.trimEnd() + "\n" + text) }
        Press("Clear", Modifier.weight(1f), "trash", enabled = p.lyrics.isNotEmpty(), tip = "Empties the box. Undo brings the words back.") { focus.clearFocus(); s.lyrics("") } }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { Press("Open a file", Modifier.weight(1f), "open", tip = "A text, .srt or .lrc file") { open.launch(arrayOf("*/*")) }
        Press("English letters", Modifier.weight(1f), "text", enabled = p.lyrics.any { Romanizer.scriptOf(it.toString()) != null }, tip = "Change Malayalam, Tamil or Hindi script to English letters. The words stay the same; nothing is translated.") { s.english() } }
    Text("Song language", fontSize = 14.sp); Segments(LANGUAGES, p.language) { s.language(it) }
    Tick("Only part of the song is sung", partial, tip = "Leaves out lines that are not sung instead of squeezing them all in") { partial = it }
    Press("Time these lyrics", Modifier.fillMaxWidth(), "sync", main = true, enabled = p.lyrics.isNotBlank() && !s.busy, tip = "Find the moment each pasted word is sung") { s.align(partial, first) }
    Press("Tap along instead", Modifier.fillMaxWidth(), "tap", enabled = p.lyrics.isNotBlank() && !s.busy, tip = "Spreads the lyrics over the song without listening, so you can tap the timing yourself") { s.spread() }
    Head("If you do not"); Note("Listen to the singing and write down what is heard. Expect to correct some words, more so in Malayalam and Tamil.")
    Press("Write down the lyrics", Modifier.fillMaxWidth(), "ear", main = true, enabled = !s.busy) { s.transcribe(first) }
    Head("Options")
    Tick("Separate the voice first", first, tip = "Turn this on if the words or times come out wrong because the music is loud. It is much slower and needs a second download.") { first = it; s.prefs.edit().putBoolean("first", it).apply() }
    Pick("Captions", linkedMapOf("short" to "Short, up to 3 words", "medium" to "Medium, up to 6 words", "lines" to "Whole lines"), s.captionSize) { s.captionSize(it) }
}

@Composable
private fun Captions(s: Studio, time: State<Double>) {
    val p = s.project; var edit by remember { mutableStateOf<String?>(null) }; val now by remember { derivedStateOf { s.project.cuesAt(time.value).firstOrNull()?.id } }
    if (p.cues.isEmpty()) { Note("No captions yet. Add lyrics first, or add one caption at the playhead."); Press("Add a caption", icon = "add") { s.addCue() }; return }
    Note("Tap a caption to go there. Tap it again to correct its words. Underlined words were heard with doubt.")
    for (c in p.cues) { val on = c.id in s.selected
        Row((if (on) Modifier.raised(14.dp, 3.dp, look.float, look.top) else Modifier.clip(RoundedCornerShape(14.dp))).fillMaxWidth().clickable(onClickLabel = if (on) "edit" else "go there") { if (on) edit = c.id else { s.select(setOf(c.id)); s.player.seek(c.start + .02); s.view.refresh() } }.heightIn(min = 50.dp).padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(4.dp, 28.dp).clip(RoundedCornerShape(2.dp)).background(if (c.id == now) look.accent else Color.Transparent))
            Text(clock(c.start), Modifier.width(60.dp).padding(start = 8.dp), fontSize = 12.5.sp, color = look.muted)
            FlowRow(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(5.dp)) { val warn = look.check; for (w in c.words) Text(w.text, if (w.conf < .35) Modifier.drawBehind { drawLine(warn, Offset(0f, size.height), Offset(size.width, size.height), 3f) } else Modifier, color = if (c.id == now) look.accent else look.text) }
            if (on) Icon("text", 18.dp, look.accent) } }
    s.chosen.singleOrNull()?.let { c -> Head("Exact times of “${c.words.first().text}…”")
        c.words.forEachIndexed { i, w -> Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(8.dp)) { Text(w.text, Modifier.weight(1f).padding(bottom = 14.dp)); Seconds("Start", w.start, Modifier.width(104.dp)) { s.wordTime(c.id, i, it, w.end) }; Seconds("End", w.end, Modifier.width(104.dp)) { s.wordTime(c.id, i, w.start, it) } } } }
    edit?.let { id -> EditCue(s, id) { edit = null } }
}

@Composable
fun FilesSheet(s: Studio, close: () -> Unit) {
    val c = LocalContext.current; val open = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { it?.let { u -> s.readLyrics(u); close() } }
    Sheet("Lyrics files", close) {
        Note("Send the timed words to another app, or open words you already have.")
        for ((kind, about) in listOf("srt" to "Subtitles (.srt), for YouTube", "lrc" to "Karaoke words (.lrc), for music players", "lyrics.txt" to "Text with the time of every word, easy to edit"))
            Press(about, Modifier.fillMaxWidth(), "share", enabled = s.project.cues.isNotEmpty()) { share(c, s.writeLyrics(kind), "text/plain") }
        Press("Open a lyrics file", Modifier.fillMaxWidth(), "open") { open.launch(arrayOf("*/*")) } }
}

// ---------------------------------------------------------------- look
@Composable
private fun Scope(s: Studio) {
    Segments(mapOf(false to "All captions", true to "Selected only"), s.onlySelected) { s.onlySelected = it }
    if (s.onlySelected) { if (s.selected.isEmpty()) Note("Tap a caption in the timeline or in the picture."); if (s.chosen.any { it.style.isNotEmpty() }) Press("Match the other captions") { s.matchOthers() } }
}

/** A ready-made look, painted with the same brush as the video. */
@Composable
private fun Tile(s: Studio, name: String, modifier: Modifier, act: () -> Unit) {
    val painter = remember(s.fonts) { s.painter }; val wide = with(LocalDensity.current) { 170.dp.roundToPx() }; val high = wide * 5 / 12
    val picture = remember(name, painter) { val b = android.graphics.Bitmap.createBitmap(wide, high, android.graphics.Bitmap.Config.ARGB_8888); val c = android.graphics.Canvas(b)
        c.drawPaint(android.graphics.Paint().apply { shader = android.graphics.LinearGradient(0f, 0f, wide.toFloat(), high.toFloat(), 0xFF4A5F8A.toInt(), 0xFF23304A.toInt(), android.graphics.Shader.TileMode.CLAMP) })
        val st = Style().with(LOOKS.getValue(name)).let { it.copy(size = it.size * 3.1, x = .5, y = .5, width = .95, lines = "one", enter = "none", leave = "none") }
        val q = Project(cues = mutableListOf(Cue(mutableListOf(Word("Mazha", 0.0, 1.0), Word("paadum", 1.0, 2.0)), 0.0, 2.0)), style = st); for (one in painter.scene(q, 1.4, wide, high)) painter.paint(c, one, wide, high); b.asImageBitmap() }
    Column(modifier.raised(16.dp, 4.dp).clickable(onClickLabel = "use this look") { act() }.padding(6.dp)) {
        androidx.compose.foundation.Image(picture, null, Modifier.fillMaxWidth().aspectRatio(2.4f).clip(RoundedCornerShape(11.dp))); Text(name, Modifier.padding(start = 6.dp, top = 5.dp, bottom = 2.dp), fontSize = 13.sp, fontWeight = FontWeight.SemiBold) }
}

@Composable
fun Looks(s: Studio) {
    val st = s.style; fun set(k: String, v: Any) = s.style(mapOf(k to v))
    val font = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { it?.let(s::addFont) }
    Scope(s)
    Head("Ready-made looks")
    BoxWithConstraints { val n = if (maxWidth > 560.dp) 4 else if (maxWidth > 420.dp) 3 else 2; Column(verticalArrangement = Arrangement.spacedBy(10.dp)) { for (row in LOOKS.keys.chunked(n)) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { for (k in row) Tile(s, k, Modifier.weight(1f)) { s.look(k) }; repeat(n - row.size) { Spacer(Modifier.weight(1f)) } } } }
    Head("Type")
    Pick("Font", s.fonts.names.associateWith { it }, st.font, show = { k, v -> Text(v, fontFamily = remember(k, s.fonts) { FontFamily(s.fonts.face(k, 600, false)) }, maxLines = 1) }) { set("font", it) }
    s.fonts.weights(st.font)?.let { r -> Pick("Weight", linkedMapOf(400 to "Regular", 500 to "Medium", 600 to "Semi-bold", 700 to "Bold", 800 to "Extra bold", 900 to "Black").filterKeys { it in r }, st.weight) { set("weight", it) } }
    Slide("Size", st.size, 2.0, 25.0, .1, " %", 7.0, tip = "Height of the letters, as a share of the video's shorter side. You can also pinch the words in the picture.") { set("size", it) }
    Segments(linkedMapOf("none" to "As is", "lower" to "aa", "title" to "Aa", "upper" to "AA"), st.case) { set("case", it) }
    Tick("Italic", st.italic) { set("italic", it) }
    Slide("Letter space", st.letterSpacing, -8.0, 30.0, .5, " %", tip = "Room between letters") { set("letter_spacing", it) }
    Slide("Line space", st.lineHeight, .8, 2.0, .05, "", 1.15, tip = "Room between lines when a caption has more than one") { set("line_height", it) }
    Press("Add a font file", icon = "add", tip = "Use a .ttf or .otf font from this phone") { font.launch(arrayOf("*/*")) }
    Head("Colour"); Hued("Text", st.color) { set("color", it) }; Hued("Being sung", st.activeColor) { set("active_color", it) }; Hued("Already sung", st.sungColor) { set("sung_color", it) }
    Head("Outline and shadow")
    Slide("Outline", st.outline, 0.0, 20.0, .5, " %", 5.0, tip = "A line around each letter, so words stay readable over any picture") { set("outline", it) }; Hued("Outline colour", st.outlineColor, true) { set("outline_color", it) }
    Slide("Shadow drop", st.shadow, 0.0, 20.0, .5, " %", 6.0, tip = "How far below the words their shadow falls") { set("shadow", it) }; Slide("Shadow blur", st.shadowBlur, 0.0, 50.0, 1.0, " %", 12.0, tip = "How soft the shadow is") { set("shadow_blur", it) }; Hued("Shadow colour", st.shadowColor, true) { set("shadow_color", it) }
    Head("Background"); Tick("Panel behind the words", st.box, tip = "Makes captions stand out from a busy picture") { set("box", it) }
    if (st.box) { Hued("Panel colour", st.boxColor, true) { set("box_color", it) }; Slide("Padding", st.boxPad, 0.0, 120.0, 1.0, " %", 35.0) { set("box_pad", it) }; Slide("Roundness", st.boxRadius, 0.0, 100.0, 1.0, " %", 30.0) { set("box_radius", it) } }
    Head("Place"); Note("Or drag the words in the picture.")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { for ((n, y) in linkedMapOf("Top" to .2, "Middle" to .5, "Lower" to .58, "Bottom" to .86)) Box(Modifier.weight(1f).raised(14.dp, 3.dp).clickable { s.style(mapOf("x" to .5, "y" to y), "Place caption") }.heightIn(min = 46.dp), Alignment.Center) { Text(n, fontSize = 13.sp) } }
    Slide("Across", st.x, 0.0, 100.0, .5, " %", .5, 100.0) { set("x", it) }; Slide("Down", st.y, 0.0, 100.0, .5, " %", .58, 100.0) { set("y", it) }; Slide("Text width", st.width, 15.0, 100.0, 1.0, " %", .84, 100.0, tip = "How wide a line may get before it wraps") { set("width", it) }
    Segments(linkedMapOf("left" to "Left", "center" to "Centre", "right" to "Right"), st.align, icons = mapOf("left" to "left", "center" to "center", "right" to "right")) { set("align", it) }
}

@Composable
fun Motion(s: Studio) {
    val st = s.style; val all = s.project.style; fun set(k: String, v: Any) = s.style(mapOf(k to v))
    fun whole(k: String, v: Any) = s.style(mapOf(k to v), whole = true)
    Scope(s)
    Head("As each word is sung")
    val ways = linkedMapOf("none" to ("Nothing" to "Plain captions"), "word" to ("Change colour" to "The word switches colour"), "fill" to ("Fill" to "Colour sweeps across the word"), "box" to ("Marker" to "A box follows the voice"), "pop" to ("Pop" to "The word grows for a moment"), "reveal" to ("Appear" to "Words show up as they are sung"))
    for (row in ways.keys.chunked(2)) Row(Modifier.height(IntrinsicSize.Min), Arrangement.spacedBy(10.dp)) { for (k in row) { val (n, about) = ways.getValue(k); val on = st.karaoke == k
        Column((if (on) Modifier.inset(16.dp) else Modifier.raised(16.dp, 4.dp)).weight(1f).fillMaxHeight().clickable { set("karaoke", k) }.padding(12.dp)) { Text(n, color = if (on) look.accent else look.text, fontWeight = FontWeight.Bold, fontSize = 14.sp); Note(about) } } }
    if (st.karaoke == "box") Hued("Marker colour", st.wordBoxColor, true) { set("word_box_color", it) }
    Head("Lines on screen"); Segments(linkedMapOf("one" to "One at a time", "scroll" to "Scroll with the song"), all.lines) { whole("lines", it) }
    Slide("Lines around", all.around.toDouble(), 0.0, 3.0, 1.0, "", 1.0, enabled = all.lines == "scroll", tip = "In a scroll: how many lines show before and after the one being sung") { whole("around", it.toInt()) }
    Slide("Their strength", all.dim, 10.0, 100.0, 5.0, " %", 45.0, enabled = all.lines == "scroll", tip = "In a scroll: how clearly the other lines show") { whole("dim", it) }
    Head("Captions coming and going")
    Pick("Arrive", linkedMapOf("none" to "Cut", "fade" to "Fade", "rise" to "Rise", "pop" to "Pop"), st.enter) { set("enter", it) }; Pick("Leave", linkedMapOf("none" to "Cut", "fade" to "Fade"), st.leave) { set("leave", it) }
    Slide("Duration", st.anim, 0.0, 1.0, .05, " s", .15, tip = "How long captions take to arrive and leave") { set("anim", it) }
}

// ---------------------------------------------------------------- clips
@Composable
fun Clips(s: Studio) {
    s.rev; val p = s.project; var here by remember { mutableStateOf(false) }
    val video = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { it?.let { u -> s.addVideo(u, here) } }; val sound = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { it?.let { u -> s.addSound(u) } }
    p.piece(s.clip)?.let { x -> Head(if (x is Sound) "Chosen: ${if (x.extra) x.name else "Original sound"}" else "Chosen: a part of the picture")
        Slide("Speed", x.speed, 25.0, 400.0, 5.0, " %", 1.0, 100.0, tip = "Slower or faster, with the same pitch. Captions keep up and the rest makes room.") { s.speed(x.id, it) }
        Slide("Fade in", x.fadeIn, 0.0, 5.0, .1, " s", tip = "Seconds for the clip to come up from black and silence") { s.fade(x.id, true, it) }; Slide("Fade out", x.fadeOut, 0.0, 5.0, .1, " s", tip = "Seconds for the clip to go down to black and silence") { s.fade(x.id, false, it) } }
        ?: Note("Tap a clip in the timeline for its speed and fades. Here you line up picture and sound.")
    for ((track, lane) in p.tracks()) { val one = lane.minBy { it.offset }; val x = one as? Sound
        Card(Modifier.fillMaxWidth(), 14.dp) {
            Row(verticalAlignment = Alignment.CenterVertically) { Icon(if (x == null) "film" else if (x.extra) "music" else "volume", 20.dp, look.accent); Ellipsis(if (x == null) "Picture" else if (x.extra) x.name else "Original sound", Modifier.weight(1f).padding(start = 10.dp))
                if (x != null) { val off = lane.all { (it as Sound).muted }; Round(if (off) "mute" else "volume", if (off) "Silent. Tap to hear it" else "Silence this sound", on = off, size = 44.dp) { s.sound(track, "Mute sound", "") { it.muted = !off } }; if (x.extra) Round("trash", "Remove this sound", size = 44.dp, flat = true) { s.removeSound(track) } } }
            Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(5.dp)) { Seconds("Starts at", one.offset, Modifier.weight(1.5f)) { s.moveTrack(track, it) }
                for ((by, t) in listOf(-.1 to "−0.1", -.01 to "−.01", .01 to "+.01", .1 to "+0.1")) Box(Modifier.weight(1f).raised(12.dp, 3.dp).clickable(onClickLabel = "move ${abs(by)} seconds ${if (by < 0) "earlier" else "later"}") { s.moveTrack(track, one.offset + by) }.height(48.dp), Alignment.Center) { Text(t, fontSize = 12.5.sp) } }
            if (x != null) { Slide("Volume", x.gain, -30.0, 12.0, .5, " dB", hue = Hue.BLUE, tip = "Loudness of this sound in the mix") { v -> s.sound(track, "Change volume", "gain") { it.gain = v } }
                if (x.extra && s.info?.hasAudio == true && p.sounds.any { !it.extra }) Press("Match to the original sound", Modifier.fillMaxWidth(), "sync", enabled = !s.busy, tip = "Listens for the same song in both and lines them up. Use it for a studio track of the same performance.") { s.matchSound(track) } } } }
    Tick("Captions move with their sound", s.follow, tip = "Moving the sung track carries its captions along") { s.follow = it }
    Head("Add")
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { Press("At the end", Modifier.weight(1f), "film", enabled = !s.busy, tip = "Join another video or photo on at the end") { here = false; video.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo)) }; Press("At the playhead", Modifier.weight(1f), "photo", enabled = !s.busy, tip = "Put a video or photo in where you are") { here = true; video.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo)) } }
    Note("Videos and photos."); Press("Add a sound file", Modifier.fillMaxWidth(), "music", enabled = !s.busy, tip = "A studio version, music or a voice-over from a file") { sound.launch(arrayOf("audio/*", "video/*")) }
    Press("Record a microphone or sing", Modifier.fillMaxWidth(), "mic") { sing(s) }
    Press("Separate singer and music", Modifier.fillMaxWidth(), "split", enabled = !s.busy && s.hasSound, tip = "Two tracks from one song. Works on this phone and takes a while.") { s.separate() }
}

// ---------------------------------------------------------------- sound
private class Knob(val key: String, val name: String, val lo: Double, val hi: Double, val step: Double, val unit: String, val scale: Double, val tip: String, val get: (AudioFx) -> Double)

private val CLEAN = listOf(Knob("denoise", "Noise", 0.0, 100.0, 1.0, " %", 100.0, "Takes away steady noise such as hiss, a fan or an air conditioner. High settings can make a voice sound thin or watery.") { it.denoise },
    Knob("pops", "Pops, clicks", 0.0, 100.0, 1.0, " %", 100.0, "Repairs clicks and crackle, and softens the thump of p and b on the microphone. High settings can weaken a bass drum.") { it.pops },
    Knob("rumble", "Rumble", 0.0, 100.0, 1.0, " %", 100.0, "Takes away deep noise such as wind, traffic and bumps on the microphone.") { it.rumble })
private val CLEAN2 = listOf(Knob("deess", "Soften s", 0.0, 100.0, 1.0, " %", 100.0, "Turns down sharp s and sh sounds") { it.deess }, Knob("gate", "Gate", 0.0, 100.0, 1.0, " %", 100.0, "Silence between phrases. Set too high, it cuts off soft words.") { it.gate })
private val BODY = listOf(Knob("character", "Voice size", -6.0, 6.0, .5, " st", 1.0, "Left sounds bigger and deeper, right smaller and brighter. The notes stay the same.") { it.character }, Knob("warmth", "Warmth", -12.0, 12.0, .5, " dB", 1.0, "Body of the voice, around 250 Hz. Lower it if the voice sounds muddy.") { it.warmth },
    Knob("air", "Air", -12.0, 12.0, .5, " dB", 1.0, "Breath and shine, above 12 kHz") { it.air }, Knob("drive", "Grit", 0.0, 100.0, 1.0, " %", 100.0, "Adds a rough edge, like singing into an old amplifier") { it.drive }, Knob("double", "Doubling", 0.0, 100.0, 1.0, " %", 100.0, "A second voice close beside, for a fuller sound") { it.double })
private val PACE = listOf(Knob("pitch", "Pitch", -12.0, 12.0, .5, " st", 1.0, "In semitones; 12 is one octave") { it.pitch }, Knob("tempo", "Speed", 50.0, 200.0, 1.0, " %", 100.0, "The video and captions follow the sound") { it.tempo })
private val SPACE = listOf(Knob("reverb", "Reverb", 0.0, 100.0, 1.0, " %", 100.0, "Echoes of a room around the voice") { it.reverb }, Knob("reverb_size", "Room size", 0.0, 100.0, 1.0, " %", 100.0, "From a small room to a large hall") { it.reverbSize }, Knob("reverb_damping", "Softness", 0.0, 100.0, 1.0, " %", 100.0, "Higher sounds like curtains and carpet, lower like bare walls") { it.reverbDamping },
    Knob("echo", "Echo", 0.0, 80.0, 1.0, " %", 100.0, "Distinct repeats of the sound") { it.echo }, Knob("echo_time", "Echo gap", .05, 1.0, .01, " s", 1.0, "Time between repeats") { it.echoTime }, Knob("echo_feedback", "Echo repeats", 0.0, 85.0, 1.0, " %", 100.0, "How long the repeats go on") { it.echoFeedback })
private val TONE = listOf(Knob("bass", "Bass", -15.0, 15.0, .5, " dB", 1.0, "Drums and low notes, around 120 Hz and below") { it.bass }, Knob("presence", "Voice", -15.0, 15.0, .5, " dB", 1.0, "Clarity of the words, around 3 kHz") { it.presence }, Knob("treble", "Treble", -15.0, 15.0, .5, " dB", 1.0, "Sparkle and breath, above 8 kHz") { it.treble }, Knob("highpass", "Low cut", 20.0, 400.0, 5.0, " Hz", 1.0, "Gently turns down everything below this") { it.highpass })
private val PRESS = listOf(Knob("comp_threshold", "Threshold", -50.0, 0.0, 1.0, " dB", 1.0, "Sound louder than this gets turned down") { it.compThreshold }, Knob("comp_ratio", "Ratio", 1.0, 20.0, .5, " : 1", 1.0, "How strongly it is turned down") { it.compRatio }, Knob("comp_attack", "Attack", .5, 100.0, .5, " ms", 1.0, "How quickly it reacts. Slower keeps the punch of drums") { it.compAttack },
    Knob("comp_release", "Release", 20.0, 800.0, 10.0, " ms", 1.0, "How quickly it lets go again") { it.compRelease }, Knob("comp_makeup", "Make-up", 0.0, 18.0, .5, " dB", 1.0, "Turns the evened-out sound back up") { it.compMakeup })

@Composable
fun Sounded(s: Studio) {
    val fx = s.fxOf; val plain = remember { AudioFx() }
    @Composable fun rows(k: List<Knob>, hue: Hue) { for (x in k) if (x.key != "tempo" || s.fxTrack.isEmpty()) Slide(x.name, x.get(fx), x.lo, x.hi, x.step, x.unit, x.get(plain), x.scale, x.tip, hue, fx.enabled) { s.fx(mapOf(x.key to it)) } }
    Scoped(s)
    Pick("Change", linkedMapOf("" to "Everything you hear") + s.project.soundLanes().mapValues { (_, v) -> if (v[0].extra) v[0].name else "Original sound" }, s.fxTrack) { s.fxTrack = it }
    Tick("Use these changes", fx.enabled, tip = "Turn off to hear the original") { s.fx(mapOf("enabled" to it), "Compare sound") }
    Pick("Start from", SOUNDS.keys.associateWith { it }, null) { s.fxLook(it) }
    Head("Clean up"); Press("Clean up this sound", Modifier.fillMaxWidth(), "wave", tip = "Less noise, pops, clicks and rumble, and softer s sounds, as a start") { s.fx(SOUNDS.getValue("Clean recording"), "Clean up sound") }
    rows(CLEAN, Hue.BLUE); Text("Hum", fontSize = 14.sp); Segments(linkedMapOf(0 to "Off", 50 to "50 Hz", 60 to "60 Hz"), fx.hum) { s.fx(mapOf("hum" to it)) }; Note("The buzz of mains electricity: 50 Hz in India and Europe, 60 Hz in North America."); rows(CLEAN2, Hue.BLUE)
    Head("Character"); rows(BODY, Hue.VIOLET); Head("Pitch and speed"); rows(PACE, Hue.VIOLET); if (s.fxTrack.isNotEmpty()) Note("Speed is set for everything together, or for one clip under Clips.")
    Head("Space"); rows(SPACE, Hue.BLUE); Head("Tone"); rows(TONE, Hue.ORANGE)
    Head("Compression"); Tick("Even out loud and quiet parts", fx.compOn) { s.fx(mapOf("comp_on" to it)) }; if (fx.compOn) rows(PRESS, Hue.PINK)
    Head("Level"); Slide("Volume", fx.gain, -24.0, 18.0, .5, " dB", tip = "Loudness of the finished sound, here and in the saved video") { s.fx(mapOf("gain" to it)) }
    Tick("Prevent clipping", fx.limiter, tip = "Holds back sudden peaks so they do not crackle") { s.fx(mapOf("limiter" to it)) }
}

/** The sound as a picture: its wave, its notes from low to high, or how much of it is loud and quiet. */
@Composable
private fun Scoped(s: Studio) {
    var kind by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("wave") }; val l = look; val tick = remember { mutableIntStateOf(0) }; val wave = remember { FloatArray(2048) }
    LaunchedEffect(kind) { while (true) { if (s.player.playing) { s.player.recent(wave); tick.intValue++; withFrameNanos { } } else delay(100) } }
    val spread by produceState<FloatArray?>(null, s.rev, kind) { if (kind == "levels") { val x = s.project.sung()?.let { s.project.fileOf(it) }?.let { s.shape(it) }; s.shaped; value = withContext(Dispatchers.Default) { x?.let { a -> FloatArray(40).also { h -> var i = 0; while (i < a.size) { var t = 0f; for (k in i until min(i + 20, a.size)) t = max(t, a[k]); val db = 20 * ln(max(t, 1e-4f)) / ln(10f); h[((db + 60) / 60 * 39).toInt().coerceIn(0, 39)]++; i += 20 }; val m = h.max(); if (m > 0) for (k in h.indices) h[k] /= m } } } } }
    Canvas(Modifier.fillMaxWidth().height(84.dp).inset(16.dp).semantics { contentDescription = "Picture of the sound" }) {
        tick.intValue; val w = size.width; val h = size.height; val b = Brush.verticalGradient(listOf(Hue.BLUE.b, Hue.VIOLET.a))
        when (kind) {
            "wave" -> { val path = Path(); for (i in 0 until 400) { val v = wave[i * 5].coerceIn(-1f, 1f); val x = w * i / 399f; val y = h / 2 - v * h * .46f; if (i == 0) path.moveTo(x, y) else path.lineTo(x, y) }; drawPath(path, Hue.BLUE.brush, style = Stroke(2.dp.toPx())) }
            "notes" -> { val x = FloatArray(2048) { wave[it] * (.5f - .5f * kotlin.math.cos(2 * Math.PI * it / 2048).toFloat()) }; val re = FloatArray(1025); val im = FloatArray(1025); Fft(2048).forward(x, re, im); val n = 42
                for (i in 0 until n) { val lo = 40 * Math.pow(400.0, i / n.toDouble()); val hi = 40 * Math.pow(400.0, (i + 1) / n.toDouble()); var t = 0f; for (k in (lo / 23.4).toInt().coerceAtLeast(1)..max((lo / 23.4).toInt().coerceAtLeast(1), (hi / 23.4).toInt().coerceAtMost(1023))) t = max(t, re[k] * re[k] + im[k] * im[k]); val v = ((10 * ln(t / 250000f + 1e-9f) / ln(10f) + 66) / 66).coerceIn(.02f, 1f)
                    drawRoundRect(b, Offset(w * (i + .15f) / n, h - h * .92f * v), Size(w / n * .7f, h * .92f * v), CornerRadius(5f)) } }
            else -> spread?.let { a -> a.forEachIndexed { i, v -> drawRoundRect(if (i >= 39) androidx.compose.ui.graphics.SolidColor(l.playhead) else b, Offset(w * (i + .15f) / 40, h - h * .92f * max(.015f, v)), Size(w / 40 * .7f, h * .92f * max(.015f, v)), CornerRadius(5f)) } }
        } }
    Segments(linkedMapOf("wave" to "Wave", "notes" to "Low to high", "levels" to "Loudness"), kind) { kind = it }
    Note(when (kind) { "wave" -> "Moves while the song plays."; "notes" -> "Bass on the left, treble on the right, while the song plays."; else -> "How much of the song is quiet (left) and loud (right). A pink bar means it reaches the very top." })
}

// ---------------------------------------------------------------- colour
@Composable
fun Coloured(s: Studio, time: State<Double>) {
    s.rev; val g = s.project.grade; fun set(k: String, v: Any) = s.grade(mapOf(k to v))
    Tick("Use these changes", g.enabled, tip = "Turn off to compare with the original picture") { s.grade(mapOf("enabled" to it), "Compare picture") }
    Pick("Start from", GRADES.keys.associateWith { it }, GRADES.keys.firstOrNull { Grade().with(GRADES.getValue(it)) == g.copy(enabled = true) }, none = "Your own") { s.gradeLook(it) }
    Head("Light")
    Slide("Brightness", g.brightness, -100.0, 100.0, hue = Hue.ORANGE, tip = "Lighter or darker overall. Bright parts are held back so they keep their detail.") { set("brightness", it) }
    Slide("Contrast", g.contrast, -100.0, 100.0, hue = Hue.ORANGE, tip = "Pushes dark and bright apart for more punch, or together for a softer look.") { set("contrast", it) }
    Slide("Highlights", g.highlights, -100.0, 100.0, hue = Hue.ORANGE, tip = "Changes only the bright parts, such as sky or a lit face.") { set("highlights", it) }
    Slide("Shadows", g.shadows, -100.0, 100.0, hue = Hue.ORANGE, tip = "Changes only the dark parts. Raise it to see into a dark room.") { set("shadows", it) }
    Head("Colour")
    Slide("Saturation", g.saturation, -100.0, 100.0, hue = Hue.PINK, tip = "Strength of colour. All the way down is black and white.") { set("saturation", it) }
    Slide("Warmth", g.warmth, -100.0, 100.0, hue = Hue.PINK, tip = "Right is golden like evening sun, left is blue like early morning.") { set("warmth", it) }
    Slide("Tint", g.tint, -100.0, 100.0, hue = Hue.PINK, tip = "Corrects a green or pink cast. Tube lights often need a little to the right.") { set("tint", it) }
    Curve(s, time)
    Head("Finish")
    Slide("Sharpness", g.sharpness, 0.0, 100.0, tip = "Makes edges crisper. A little helps phone video; a lot looks harsh.") { set("sharpness", it) }
    Slide("Vignette", g.vignette, -100.0, 100.0, tip = "Darkens the edges to draw the eye in. Left makes them lighter instead.") { set("vignette", it) }
    Slide("Vignette size", g.vignetteSize, 0.0, 100.0, default = 50.0, enabled = g.vignette != 0.0, tip = "How much of the middle stays clear.") { set("vignette_size", it) }
    Press("Back to the original picture", Modifier.fillMaxWidth(), "undo", enabled = !g.neutral || !g.enabled) { s.gradeLook("Original") }
}

@Composable
private fun Curve(s: Studio, time: State<Double>) {
    var ch by remember { mutableStateOf("rgb") }; val l = look; val g = s.project.grade
    Head("Curves"); Segments(linkedMapOf("rgb" to "All", "r" to "Red", "g" to "Green", "b" to "Blue"), ch) { ch = it }
    var bars by remember { mutableStateOf<Array<FloatArray>?>(null) }; val still by remember { derivedStateOf { if (s.player.playing) -1 else (time.value * 10).toInt() } }
    LaunchedEffect(s.rev, still) { if (still >= 0 && s.info?.hasVideo == true) { delay(150); s.view.picture(s.copy(), time.value, 96, 96, false) { b -> val px = IntArray(96 * 96); b.getPixels(px, 0, 96, 0, 0, 96, 96)
        val h = Array(4) { FloatArray(64) }; for (p in px) { val r = p shr 16 and 255; val gg = p shr 8 and 255; val bb = p and 255; h[0][(r * 3 + gg * 6 + bb) / 10 / 4]++; h[1][r / 4]++; h[2][gg / 4]++; h[3][bb / 4]++ }; for (a in h) { val m = a.sorted()[60].coerceAtLeast(1f); for (i in a.indices) a[i] = min(1f, a[i] / m) }; bars = h } } }
    val points = g.curve(ch); val now by rememberUpdatedState(points)
    val ink = when (ch) { "r" -> Color(0xFFE5484D); "g" -> Color(0xFF2FA36B); "b" -> Color(0xFF4D7CFF); else -> l.accent }
    Canvas(Modifier.fillMaxWidth().widthIn(max = 420.dp).aspectRatio(1.35f).inset(16.dp).semantics { contentDescription = "Curve with ${points.size} points" }.pointerInput(ch) {
        val pad = 14.dp.toPx()
        awaitEachGesture { val d = awaitFirstDown(); d.consume(); val w = size.width - 2 * pad; val h = size.height - 2 * pad
            fun spot(o: Offset) = listOf(((o.x - pad) / w).toDouble().coerceIn(0.0, 1.0), (1 - (o.y - pad) / h).toDouble().coerceIn(0.0, 1.0))
            val list = now.map { it.toMutableList() }.toMutableList(); val p0 = spot(d.position)
            var i = list.indices.minBy { abs(list[it][0] - p0[0]) * w }; if (abs(list[i][0] - p0[0]) * w > 26.dp.toPx() && list.size < 8) { list += p0.toMutableList(); list.sortBy { it[0] }; i = list.indexOfFirst { it == p0 } }
            s.begin("Bend curve"); fun send(c: List<List<Double>>) = s.live { p -> p.grade = p.grade.copy(curves = p.grade.curves + (ch to c.map { q -> q.map { Math.rint(it * 1000) / 1000 } })) }
            send(list); var out = false
            while (true) { val e = awaitPointerEvent(); val c = e.changes.first(); c.consume(); if (!c.pressed) break; val q = spot(c.position)
                val edge = i == 0 || i == list.size - 1; out = !edge && (c.position.y < -40 || c.position.y > size.height + 40)
                list[i][1] = q[1]; list[i][0] = if (i == 0) min(q[0], list[1][0] - .03).coerceAtLeast(0.0) else if (i == list.size - 1) max(q[0], list[i - 1][0] + .03).coerceAtMost(1.0) else q[0].coerceIn(list[i - 1][0] + .03, list[i + 1][0] - .03)
                send(if (out) list.filterIndexed { k, _ -> k != i } else list) }
            s.finish() } }) {
        val pad = 14.dp.toPx(); val w = size.width - 2 * pad; val h = size.height - 2 * pad; fun at(x: Double, y: Double) = Offset(pad + w * x.toFloat(), pad + h * (1 - y.toFloat()))
        bars?.get(listOf("rgb", "r", "g", "b").indexOf(ch))?.forEachIndexed { i, v -> drawRect(ink.copy(alpha = .16f), Offset(pad + w * i / 64, pad + h * (1 - v)), Size(w / 64, h * v)) }
        for (k in 1..3) { drawLine(l.line, at(k / 4.0, 0.0), at(k / 4.0, 1.0), 1f); drawLine(l.line, at(0.0, k / 4.0), at(1.0, k / 4.0), 1f) }; drawLine(l.faint, at(0.0, 0.0), at(1.0, 1.0), 1.5f)
        val path = Path(); for (i in 0..80) { val o = at(i / 80.0, Curves.spline(points, i / 80.0).coerceIn(0.0, 1.0)); if (i == 0) path.moveTo(o.x, o.y) else path.lineTo(o.x, o.y) }; drawPath(path, ink, style = Stroke(2.5.dp.toPx()))
        for (p in points) { drawCircle(l.knob, 8.dp.toPx(), at(p[0], p[1])); drawCircle(ink, 5.dp.toPx(), at(p[0], p[1])) } }
    Note("Touch the line to add a point and drag it. Up is brighter. Drag a point off the top or bottom to remove it."); Press("Straighten this curve", enabled = points.size > 2 || points != listOf(listOf(0.0, 0.0), listOf(1.0, 1.0))) { s.grade(mapOf("curves" to g.curves + (ch to listOf(listOf(0.0, 0.0), listOf(1.0, 1.0)))), "Straighten curve") }
}

// ---------------------------------------------------------------- shape
@Composable
fun Shaped(s: Studio) {
    s.rev; val f = s.project.frame; val one = s.placed.firstOrNull(); val (w, h) = s.project.canvas(s.info); val filmed = s.info?.let { one?.turned(it.width, it.height) }; val cut = filmed != null && f.size(filmed.first, filmed.second) != filmed
    if (one == null) { Note("This project has no picture yet. Add a photo or video under Clips."); return }
    Note("The shape of the finished video. Captions keep their place in the new shape.")
    Segments(linkedMapOf("original" to "Same", "9:16" to "9:16", "4:5" to "4:5", "1:1" to "1:1", "16:9" to "16:9"), f.shape) { s.frame(f.copy(shape = it)) }
    Note(when (f.shape) { "9:16" -> "Upright: Reels, Shorts and Stories."; "4:5" -> "Slightly upright: Instagram feed."; "1:1" -> "Square: Instagram feed and Shorts."; "16:9" -> "Wide: normal YouTube videos and TVs."; else -> "The shape the video was filmed in." } + " It will be $w by $h.")
    Head("Fitting the picture"); Segments(linkedMapOf("crop" to "Fill", "blur" to "Blurred sides", "black" to "Black sides"), f.fill, enabled = cut) { s.frame(f.copy(fill = it)) }
    Slide("Keep part", f.pan, 0.0, 100.0, 1.0, " %", .5, 100.0, enabled = cut && f.fill == "crop", tip = "Which part of the picture to keep when its edges are cut off") { s.frame(f.copy(pan = it)) }
    Head("Turn and place"); Note(if (s.project.shots.size == 1) "Changes the video." else if (s.placed.size == 1) "Changes the clip you chose in the timeline." else "Changes every clip. Tap one in the timeline to change only that one.")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Press("Turn", Modifier.weight(1f), "turn", tip = "A quarter turn to the right") { val t = (one.turn + 90) % 360; s.placePicture { it.turn = t } }; Press("Mirror", Modifier.weight(1f), "flip", tip = "Swap left and right, as in a selfie") { val m = !one.mirror; s.placePicture { it.mirror = m } } }
    Slide("Zoom", one.zoom, 10.0, 400.0, 1.0, " %", 1.0, 100.0, tip = "Above 100 % goes closer, below leaves black around the picture") { v -> s.placePicture(key = "zoom") { it.zoom = v } }
    Slide("Across", one.x, -100.0, 100.0, 1.0, " %", 0.0, 100.0) { v -> s.placePicture(key = "x") { it.x = v } }; Slide("Up or down", one.y, -100.0, 100.0, 1.0, " %", 0.0, 100.0, tip = "Right is down, left is up") { v -> s.placePicture(key = "y") { it.y = v } }
    Press("Put the picture back", Modifier.fillMaxWidth(), "undo", tip = "As it was filmed: not turned, mirrored, zoomed or moved") { s.placePicture { it.turn = 0; it.mirror = false; it.zoom = 1.0; it.x = 0.0; it.y = 0.0 } }
}
