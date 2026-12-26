package app.varikal.ui

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioDeviceInfo
import android.view.Surface
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.AndroidEmbeddedExternalSurface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import app.varikal.core.Cue
import app.varikal.media.Camera
import app.varikal.media.Microphone
import app.varikal.render.CaptionPainter
import kotlinx.coroutines.delay
import java.io.File
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min

fun allowed(c: Context, what: String) = ContextCompat.checkSelfPermission(c, what) == PackageManager.PERMISSION_GRANTED

/** The words, moving up with the song. The line to sing is in the middle and fills with colour. */
@Composable
fun Rolling(cues: List<Cue>, now: () -> Double, modifier: Modifier, ink: Color, lit: Color, faint: Color) {
    val face = LocalContext.current.assets.let { a -> remember { android.graphics.Typeface.createFromAsset(a, "fonts/VarikalUI-Bold.ttf") } }
    val text = cues.joinToString(" ") { it.text }
    Canvas(modifier.semantics { contentDescription = if (cues.isEmpty()) "No lyrics yet" else "Lyrics: ${text.take(300)}" }) { rolling(cues, now(), ink, lit, faint, face) }
}

private fun DrawScope.rolling(cues: List<Cue>, t: Double, ink: Color, lit: Color, faint: Color, face: android.graphics.Typeface) {
    if (cues.isEmpty() || size.height < 20) return
    val p = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { typeface = face; textSize = min(min(size.width / 11, 34.sp.toPx()), size.height / 4.2f) }
    val (at, _) = CaptionPainter.scrollAt(cues, t); val gap = p.textSize * .55f; val line = p.textSize * 1.24f; val k = at.toInt().coerceIn(0, cues.size - 1); val space = p.measureText(" ")
    class Row(val words: List<Pair<app.varikal.core.Word, Float>>, val w: Float)
    fun rows(c: Cue): List<Row> { val out = mutableListOf<Row>(); var now = mutableListOf<Pair<app.varikal.core.Word, Float>>(); var x = 0f
        for (w in c.words) { val l = p.measureText(w.text); if (now.isNotEmpty() && x + l > size.width * .94f) { out += Row(now, x - space); now = mutableListOf(); x = 0f }; now += w to x; x += l + space; if (w.br) { out += Row(now, x - space); now = mutableListOf(); x = 0f } }
        if (now.isNotEmpty()) out += Row(now, x - space); return out }
    val laid = HashMap<Int, List<Row>>(); fun of(i: Int) = laid.getOrPut(i) { rows(cues[i]) }
    fun tall(i: Int) = of(i).size * line
    val next = min(k + 1, cues.size - 1); val part = (at - k).toFloat().coerceIn(0f, 1f)
    val step = if (next > k) (tall(k) + tall(next)) / 2 + gap else 0f; val c = drawContext.canvas.nativeCanvas
    fun put(i: Int, middle: Float) { val near = (1 - kotlin.math.abs(i - at).toFloat()).coerceIn(0f, 1f); var y = middle - tall(i) / 2
        for (r in of(i)) { val x0 = (size.width - r.w) / 2; for ((w, x) in r.words) { val b = y + line * .78f; val l = p.measureText(w.text)
            p.color = CaptionPainter.mix(faint.toArgb(), ink.toArgb(), near); c.drawText(w.text, x0 + x, b, p)
            val f = ((t - w.start) / max(.01, w.end - w.start)).coerceIn(0.0, 1.0).toFloat(); if (f > 0 && i <= at + .5) clipRect(0f, y, x0 + x + l * f, y + line) { p.color = lit.copy(alpha = .35f + .65f * near).toArgb(); drawContext.canvas.nativeCanvas.drawText(w.text, x0 + x, b, p) } }; y += line } }
    var y = size.height / 2 - step * part; put(k, y); var i = k; var up = y
    while (i > 0 && up > -size.height * .2f) { up -= (tall(i) + tall(i - 1)) / 2 + gap; i--; put(i, up) }
    i = k; while (i < cues.size - 1 && y < size.height * 1.2f) { y += (tall(i) + tall(i + 1)) / 2 + gap; i++; put(i, y) }
}

/** Remembers the microphone while the screen is open. */
@Composable
private fun rememberMic(on: Boolean, device: AudioDeviceInfo?): Microphone? {
    val c = LocalContext.current; var mic by remember { mutableStateOf<Microphone?>(null) }
    DisposableEffect(on, device?.id) { val m = if (on) try { Microphone(c, device).takeIf { it.works }?.also { it.start() } } catch (_: Exception) { null } else null; mic = m; onDispose { m?.close(); mic = null } }
    return mic
}

@Composable
private fun Meter(mic: Microphone?) {
    var v by remember { mutableFloatStateOf(0f) }; val l = look; LaunchedEffect(mic) { while (true) { v = max((mic?.level ?: 0f), v * .86f); delay(33) } }
    Canvas(Modifier.fillMaxWidth().height(20.dp).inset(10.dp, 2.dp, l.track).semantics { contentDescription = "Loudness of the microphone" }) {
        val x = ((20 * log10(max(v, 1e-3f)) + 60) / 60).coerceIn(0f, 1f); val r = CornerRadius(5.dp.toPx())
        drawRoundRect(if (v > .97f) Brush.horizontalGradient(listOf(l.playhead, l.playhead)) else Hue.BLUE.brush, Offset(4f, 4f), Size((size.width - 8) * x, size.height - 8), r); for (m in listOf(.7f, .9f)) drawLine(l.text.copy(alpha = .5f), Offset(size.width * m, 3f), Offset(size.width * m, size.height - 3), 2f) }
}

@Composable
fun Sing(s: Studio) {
    s.rev; val c = LocalContext.current; val owner = LocalLifecycleOwner.current; val p = s.project; val time = rememberTime(s)
    var hear by remember { mutableStateOf(allowed(c, Manifest.permission.RECORD_AUDIO)) }; var see by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r -> r[Manifest.permission.RECORD_AUDIO]?.let { hear = it; if (!it) s.say("Without the microphone nothing can be recorded. You can allow it in the phone's settings, under Apps, Varikal.") }; r[Manifest.permission.CAMERA]?.let { see = it; if (!it) s.say("Without the camera only your voice is recorded. You can allow it in the phone's settings, under Apps, Varikal.") } }
    LaunchedEffect(Unit) { if (!hear) ask.launch(arrayOf(Manifest.permission.RECORD_AUDIO)) }
    var plugged by remember { mutableIntStateOf(0) }
    DisposableEffect(Unit) { val m = c.getSystemService(android.media.AudioManager::class.java); val cb = object : android.media.AudioDeviceCallback() { override fun onAudioDevicesAdded(a: Array<out AudioDeviceInfo>?) { plugged++ }; override fun onAudioDevicesRemoved(a: Array<out AudioDeviceInfo>?) { plugged++ } }; m.registerAudioDeviceCallback(cb, null); onDispose { m.unregisterAudioDeviceCallback(cb) } }
    val ins = remember(plugged) { Microphone.inputs(c) }; val outs = remember(plugged) { Microphone.outputs(c) }; var input by remember { mutableIntStateOf(0) }; var output by remember { mutableIntStateOf(0) }
    val inDev = ins.firstOrNull { it.id == input }; val outDev = outs.firstOrNull { it.id == output }; val mic = rememberMic(hear, inDev)
    val tracks = p.soundLanes(); var music by remember { mutableStateOf(tracks.entries.lastOrNull { it.value[0].backing && !it.value[0].name.startsWith("Phone") }?.key ?: "") }
    var volume by remember { mutableDoubleStateOf(s.prefs.getFloat("volume", .8f).toDouble()) }; var late by remember { mutableDoubleStateOf(s.prefs.getFloat("late", 0f).toDouble()) }
    var muteOld by remember { mutableStateOf(true) }; var polish by remember { mutableStateOf(true) }; var muteTakes by remember { mutableStateOf(true) }
    var state by remember { mutableStateOf("") }; var count by remember { mutableIntStateOf(0) }; var start by remember { mutableDoubleStateOf(0.0) }; var file by remember { mutableStateOf<File?>(null) }; var taken by remember { mutableStateOf(false) }; var begun by remember { mutableStateOf<Long?>(null) }
    val camera = remember(see) { if (see) Camera(c, owner) { s.say(it) } else null }; var front by remember { mutableStateOf(true) }; val turn = androidx.compose.ui.platform.LocalView.current.display?.rotation ?: Surface.ROTATION_0
    DisposableEffect(camera) { onDispose { camera?.close() } }; LaunchedEffect(camera, front, turn) { camera?.start(front, turn) }
    LaunchedEffect(music) { s.alone(music) }; LaunchedEffect(volume) { s.player.volume = volume.toFloat() }; LaunchedEffect(output) { s.player.device = outDev }
    DisposableEffect(Unit) { onDispose { s.player.pause(); s.player.volume = 1f; s.player.device = null; s.alone("") } }

    /** Ends the recording and puts everything where it was sung. */
    fun stop(keep: Boolean) {
        val was = state; state = ""; if (was.isEmpty() || was == "count") return
        val m = mic ?: return; val f = file ?: return; val stopAt = s.player.position; val pace = p.fx.rate.takeIf { music.isEmpty() } ?: 1.0
        // When the singer heard a moment of the song, and when the microphone heard the singer, by the same clock.
        val ref = min(stopAt, start + 2); val heard = begun?.let { it + ((ref - start) / pace * 1e9).toLong() } ?: s.player.heardAt(ref) ?: (System.nanoTime() - ((stopAt - ref) / pace * 1e9).toLong())
        val long = m.done(); s.player.pause()
        fun place(nanos: Long) = ref + (nanos - heard) / 1e9 * pace - late / 1000
        val lead = place(m.began); val ok = keep && long > .3 && stopAt - start > .3
        if (ok) { s.addVoice(f, lead, min(long, stopAt - lead + .3), muteOld && music != "original", polish, muteTakes); taken = true } else f.delete()
        if (camera?.filming == true) camera.cut(null, ok) { t -> ContextCompat.getMainExecutor(c).execute { if (t != null) { s.addCamera(t.file, place(t.began), start, stopAt); s.say("Your voice and the video are in the timeline.") } } }
        else if (ok) s.say("Your voice is in the timeline."); if (keep && m.failed) s.say("The microphone stopped early. Another app may have taken it, or the phone is full.")
    }
    fun begin() {
        if (mic == null) { if (!hear) ask.launch(arrayOf(Manifest.permission.RECORD_AUDIO)) else s.say("The microphone could not be opened. Another app may be using it."); return }
        if (!s.ready) { s.say("The music is still being prepared: ${(s.cooking * 100).toInt().coerceIn(0, 99)} %."); return }
        start = if (s.player.position >= s.length - .5) 0.0 else s.player.position; s.player.pause(); state = "count"
    }
    LaunchedEffect(state) {
        if (state == "count") {
            val f = s.store.free(s.folder!!, "Voice", "wav"); val film = camera?.let { s.store.free(s.folder!!, "Camera", "mp4") }
            for (k in 3 downTo 1) { count = k; if (k == 1) { file = f; try { mic!!.keep(f) } catch (_: Exception) { state = ""; s.say("The recording could not start. Is the headset still connected, and is there free space?"); return@LaunchedEffect }; if (film != null) camera!!.film(film, null) { ok -> if (!ok) s.say("The camera could not film, so only your voice is recorded.") } }; delay(900) }
            s.player.seek(start); s.player.play(); state = "on"          // which starts this effect anew
        } else if (state == "on") {
            // The player forgets its clock when the song ends, so the moment is noted while it plays.
            begun = null; while (s.player.playing) { if (begun == null || s.player.position < start + 3) s.player.heardAt(start)?.let { begun = it }; delay(60) }; stop(true)
        }
    }
    fun out() { stop(false); s.place = Place.EDITOR }
    BackHandler { if (state == "on") stop(true) else { state = ""; out() } }

    val on = state.isNotEmpty(); val open = Microphone.open(outDev, c); val air = Microphone.wireless(outDev, c)
    @Composable fun Stagey(m: Modifier) = Box((if (camera != null) m.clip(androidx.compose.foundation.shape.RoundedCornerShape(22.dp)).background(Color.Black) else m.inset(22.dp, 4.dp)), Alignment.Center) {
        if (camera != null) AndroidEmbeddedExternalSurface(Modifier.fillMaxSize(), isOpaque = true) { onSurface { x, _, _ -> camera.screen(x); x.onDestroyed { camera.screen(null) } } }
        if (camera != null) Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color.Black.copy(alpha = .55f), Color.Black.copy(alpha = .15f)))))
        Rolling(p.cues, { time.value }, Modifier.fillMaxWidth().fillMaxHeight(if (camera != null) .62f else 1f).align(if (camera != null) Alignment.TopCenter else Alignment.Center).padding(14.dp), if (camera != null) Color.White else look.text, if (camera != null) Color(0xFFFFD23F) else look.accent, if (camera != null) Color.White.copy(alpha = .6f) else look.faint)
        if (p.cues.isEmpty()) Note("Time the lyrics of this song first, and they scroll here while you sing.", Modifier.padding(24.dp), if (camera != null) Color.White else look.muted)
        if (state == "count") Text("$count", fontSize = 96.sp, lineHeight = 100.sp, fontWeight = FontWeight.Bold, color = if (camera != null) Color.White else look.accent) }
    @Composable fun Controls() = Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), Arrangement.spacedBy(10.dp, Alignment.CenterHorizontally), Alignment.CenterVertically) {
        Text(clock(time.value), Modifier.weight(1f), color = look.muted, maxLines = 1, textAlign = androidx.compose.ui.text.style.TextAlign.End, fontSize = 14.sp)
        Round("prev", "To the beginning", enabled = !on) { s.player.seek(0.0) }
        Round(if (state == "on") "stop" else "record", if (state == "on") "Stop recording" else "Record", size = 76.dp, main = true, hue = Hue.PINK) { if (state == "on") stop(true) else if (state.isEmpty()) begin() }
        Round("play", "Listen", enabled = !on) { if (s.player.playing) s.player.pause() else { if (taken) s.alone(""); s.player.seek(if (taken) start else s.player.position); s.player.play() } }
        Text(clock(s.length), Modifier.weight(1f), color = look.muted, maxLines = 1, fontSize = 14.sp) }
    @Composable fun Choices() {
        if (open) Card(Modifier.fillMaxWidth(), 14.dp) { Row { Icon("help", 20.dp, look.check); Note("Put on headphones. From the phone's speaker, the music would be recorded together with your voice.", Modifier.padding(start = 10.dp)) } }
        if (air) Note("Bluetooth headphones play a little late. If your voice is late in the recording, move Voice timing to the right, often to between 150 and 300 ms. A cable has no such delay.")
        Pick("Music", linkedMapOf("" to "Everything in the project") + tracks.mapValues { (_, v) -> if (v[0].extra) v[0].name else "The original song" }, music, enabled = !on) { music = it; taken = false }
        val file2 = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { it?.let { u -> s.addSound(u, true) { t -> music = t } } }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { Press("Take the singer out", Modifier.weight(1f), "split", enabled = !on && !s.busy && s.hasSound, tip = "Makes a karaoke track from this song on the phone. A faint trace of the singer can remain.") {
            if (s.practising) { s.practiceParts(false); music = s.project.sounds.last { it.backing }.track } else s.separate { music = s.project.sounds.last { it.backing }.track } }; Press("Add music", Modifier.weight(1f), "music", enabled = !on && !s.busy, tip = "A karaoke or instrumental version from a file") { file2.launch(arrayOf("audio/*", "video/*")) } }
        Slide("Music volume", volume, 0.0, 100.0, 1.0, " %", .8, 100.0, "How loud the music is in your headphones. Does not change the video") { volume = it; s.prefs.edit().putFloat("volume", it.toFloat()).apply() }
        Text("Microphone", fontSize = 14.sp); Meter(mic); Note("Sing your loudest part. The bar should reach the lines and never turn pink.")
        if (ins.size > 1) Pick("Listen with", linkedMapOf(0 to "The phone's choice") + ins.associate { it.id to Microphone.name(it) }, input, enabled = !on) { input = it }
        if (outs.size > 1) Pick("Play on", linkedMapOf(0 to "The phone's choice") + outs.associate { it.id to Microphone.name(it) }, output, enabled = !on) { output = it }
        Tick("Film with the camera", see, enabled = !on, tip = "The video joins the project in time with your voice") { if (!it) see = false else if (allowed(c, Manifest.permission.CAMERA)) see = true else ask.launch(arrayOf(Manifest.permission.CAMERA)) }
        if (see) Press(if (front) "Use the back camera" else "Use the front camera", Modifier.fillMaxWidth(), "flip", enabled = !on) { front = !front }
        Tick("Silence the original singer", muteOld, enabled = !on) { muteOld = it }; Tick("Polish my voice", polish, enabled = !on, tip = "Less noise, an even level and some room, on your voice only. Change it later under Sound.") { polish = it }
        Tick("Silence my earlier takes", muteTakes, enabled = !on, tip = "Turn this off to sing a second voice over the first") { muteTakes = it }
        Slide("Voice timing", late, -500.0, 500.0, 5.0, " ms", 0.0, tip = "If takes sound late, move this to the right.") { late = it; s.prefs.edit().putFloat("late", it.toFloat()).apply() } }
    BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding()) { val wide = maxWidth > maxHeight * 1.05f && maxWidth > 560.dp
        Column {
            if (!on || !wide) Row(Modifier.padding(6.dp), verticalAlignment = Alignment.CenterVertically) { Round("back", "Back to the project", flat = true, enabled = !on) { out() }; Title("Sing karaoke", Modifier.weight(1f).padding(start = 6.dp), 20.sp); Round("help", "Help with karaoke", flat = true, enabled = !on) { out(); s.help = "Sing karaoke"; s.place = Place.HELP } }
            if (wide) Row(Modifier.weight(1f).padding(horizontal = 14.dp), Arrangement.spacedBy(16.dp)) { Column(Modifier.weight(1.4f)) { Stagey(Modifier.weight(1f).fillMaxWidth()); Controls() }; if (!on) Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = 16.dp), Arrangement.spacedBy(10.dp)) { Choices() } }
            else { Stagey(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp)); Controls(); if (!on) Column(Modifier.weight(if (camera != null) .7f else 1.05f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 16.dp), Arrangement.spacedBy(10.dp)) { Choices() } }
        } }
}
