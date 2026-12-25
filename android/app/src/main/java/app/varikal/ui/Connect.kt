package app.varikal.ui

import android.Manifest
import android.net.Uri
import android.view.Surface
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.AndroidEmbeddedExternalSurface
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LocalLifecycleOwner
import app.varikal.core.Cue
import app.varikal.link.PcLink
import app.varikal.media.Camera
import app.varikal.media.Microphone
import com.google.zxing.BinaryBitmap
import com.google.zxing.LuminanceSource
import com.google.zxing.NotFoundException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean

/** Finds the text of a QR code in a picture. */
fun readCode(b: android.graphics.Bitmap): String? {
    val w = b.width; val h = b.height; val px = IntArray(w * h); b.getPixels(px, 0, w, 0, 0, w, h)
    val grey = ByteArray(w * h) { val p = px[it]; (((p shr 16 and 255) * 3 + (p shr 8 and 255) * 6 + (p and 255)) / 10).toByte() }
    val src = object : LuminanceSource(w, h) { override fun getRow(y: Int, row: ByteArray?): ByteArray { val r = if (row == null || row.size < w) ByteArray(w) else row; System.arraycopy(grey, y * w, r, 0, w); return r }; override fun getMatrix() = grey }
    return try { QRCodeReader().decode(BinaryBitmap(HybridBinarizer(src)), mapOf(com.google.zxing.DecodeHintType.TRY_HARDER to true)).text } catch (_: NotFoundException) { null } catch (_: com.google.zxing.ReaderException) { null }
}

/** This phone as the camera of Varikal on a computer. The computer says when to film; the video goes there straight away. */
@Composable
fun Connect(s: Studio) {
    val c = LocalContext.current; val owner = LocalLifecycleOwner.current; val ui = rememberCoroutineScope(); val main = androidx.core.content.ContextCompat.getMainExecutor(c)
    var may by remember { mutableStateOf(allowed(c, Manifest.permission.CAMERA)) }; var stage by remember { mutableStateOf("how") }; var text by remember { mutableStateOf("") }; var words by remember { mutableStateOf<List<Cue>>(emptyList()) }
    var share by remember { mutableDoubleStateOf(-1.0) }; var film by remember { mutableStateOf("") }; var roll by remember { mutableStateOf<Pair<Double, Long>?>(null) }; var front by remember { mutableStateOf(true) }; var link by remember { mutableStateOf<PcLink?>(null) }
    val turn = androidx.compose.ui.platform.LocalView.current.display?.rotation ?: Surface.ROTATION_0; val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r -> may = r[Manifest.permission.CAMERA] ?: may; if (may) stage = "scan" else s.say("The camera is needed to read the code and to film. You can allow it in the phone's settings, under Apps, Varikal.") }
    val live = stage == "scan" || stage == "on"; val camera = remember(live) { if (live) Camera(c, owner) { t -> main.execute { s.say(t) }; link?.problem(t) } else null }
    DisposableEffect(camera) { onDispose { camera?.close() } }; LaunchedEffect(camera, front, turn, stage) { camera?.start(if (stage == "scan") false else front, turn) }
    val mic = remember(stage == "on") { if (stage == "on" && allowed(c, Manifest.permission.RECORD_AUDIO)) try { Microphone(c, null).takeIf { it.works }?.also { it.start() } } catch (_: Exception) { null } else null }; DisposableEffect(mic) { onDispose { mic?.close() } }
    DisposableEffect(link) { onDispose { link?.close() } }
    val takes = remember { HashMap<String, File>() }; val held by rememberUpdatedState(camera); val ear by rememberUpdatedState(mic); val lk by rememberUpdatedState(link)

    fun heard(e: PcLink.Event) { main.execute { when (e) {
        is PcLink.Event.State -> { text = ""; if (stage != "on") stage = "on" }
        is PcLink.Event.Lyrics -> words = e.lines
        is PcLink.Event.Film -> { film = e.take; lk?.filming = true; val f = File(c.cacheDir, "take-${System.nanoTime()}.mp4"); takes[e.take] = f; held?.film(f, ear) { ok -> if (ok) lk?.filmingNow() else { lk?.problem("The phone could not start filming."); lk?.filming = false; main.execute { film = "" } } } }
        is PcLink.Event.Roll -> roll = e.pos to (lk?.mine(e.at) ?: System.nanoTime())
        is PcLink.Event.Stop -> { val take = film; film = ""; roll = null; lk?.filming = false; if (take.isNotEmpty()) held?.cut(ear, e.keep) { t -> if (t == null) { if (e.keep) lk?.problem("The phone filmed nothing.") } else { val l = lk; Thread { val ok = l?.send(take, t.file, l.theirs(t.began)) == true; t.file.delete(); main.execute { share = -1.0; s.say(if (ok) "The video is on your computer." else "The video could not be sent. The connection was lost.") } }.start() } } }
        is PcLink.Event.Sending -> share = e.share
        PcLink.Event.Lost -> text = "The connection to the computer was lost. It comes back by itself when both are on the same network."
        PcLink.Event.Bye -> { link = null; stage = "how"; s.say("The computer has closed the connection.") } } } }

    fun join(code: String) { if (link != null) return
        if (PcLink.parse(code) == null) { text = if (code.startsWith("http://")) "That is the code for sending or getting a video. Scan the one under Sing karaoke, Phone camera." else if (Regex("https://[\\d.]+:\\d+/[\\w-]+/").matches(code)) "This code is from an older Varikal on the computer. Install the new version there first." else "That is not a code from Varikal on a computer."; return }
        text = "Connecting"; link = PcLink(code) { heard(it) }.also { it.start() } }

    LaunchedEffect(stage, camera) { if (stage == "scan" && camera != null) { val busy = AtomicBoolean(); val found = AtomicBoolean(); camera.watch(900) { jpeg -> if (busy.compareAndSet(false, true)) Thread { try { val b = android.graphics.BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size); if (!found.get()) readCode(b)?.let { t -> main.execute { if (stage == "scan") join(t) }; if (PcLink.parse(t) != null) found.set(true) } } finally { busy.set(false) } }.start() } } }
    LaunchedEffect(stage, camera, link) { if (stage == "on") { val l = link; camera?.watch(300) { l?.peek(it) } } }
    fun off() { link?.close(); link = null; stage = "how"; text = ""; film = ""; share = -1.0 }
    BackHandler { if (stage == "how") s.place = Place.HOME else if (film.isEmpty()) off() }

    if (camera == null) Column(Modifier.fillMaxSize().safeDrawingPadding().verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) { Column(Modifier.widthIn(max = 620.dp).padding(horizontal = 18.dp).padding(bottom = 24.dp), Arrangement.spacedBy(14.dp)) {
        var way by remember { mutableStateOf("wifi") }
        Row(Modifier.padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) { Round("back", "Back", flat = true) { s.place = Place.HOME }; Title("Connect to PC", Modifier.padding(start = 6.dp), 20.sp) }
        Note("The phone films while you sing at the computer. It starts and stops by itself, and the video joins your project there in time with your voice.")
        Segments(linkedMapOf("wifi" to "Wi-Fi", "usb" to "USB cable"), way) { way = it }
        Card(Modifier.fillMaxWidth()) { val steps = if (way == "wifi") listOf("Connect the phone and the computer to the same Wi-Fi.") else listOf("Plug the phone into the computer with a cable that can carry data.", "Turn on USB tethering in the phone's settings. The button below opens them.")
            (steps + listOf("On the computer, open Sing karaoke and choose Phone camera" + if (way == "usb") ", then USB cable." else ".", "Scan the code it shows.")).forEachIndexed { i, t -> Row { Text("${i + 1}", Modifier.width(26.dp), color = look.accent, fontWeight = FontWeight.Bold); Text(t, Modifier.weight(1f)) } }
            if (way == "usb") Press("Open tethering settings", Modifier.fillMaxWidth(), "link") { try { c.startActivity(android.content.Intent().setClassName("com.android.settings", "com.android.settings.TetherSettings")) } catch (_: Exception) { try { c.startActivity(android.content.Intent(android.provider.Settings.ACTION_WIRELESS_SETTINGS)) } catch (_: Exception) { s.say("Open the phone's settings and look for USB tethering.") } } } }
        Press("Scan the code", Modifier.fillMaxWidth(), "camera", main = true) { val want = listOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO).filter { !allowed(c, it) }; if (want.isEmpty()) stage = "scan" else ask.launch(want.toTypedArray()) }
        Note("The microphone helps the computer line the video up with your voice. Everything goes straight from one to the other, and never through the internet.")
    } }
    else Box(Modifier.fillMaxSize().background(Color.Black)) {
        AndroidEmbeddedExternalSurface(Modifier.fillMaxSize(), isOpaque = true) { onSurface { x, _, _ -> camera.screen(x); x.onDestroyed { camera.screen(null) } } }
        if (stage == "scan") Box(Modifier.align(Alignment.Center).size(240.dp).border(3.dp, Color.White, RoundedCornerShape(28.dp)).semantics { contentDescription = "Hold the code inside this frame" })
        else if (words.isNotEmpty()) { val now = remember { mutableDoubleStateOf(0.0) }; LaunchedEffect(roll) { while (true) { withFrameNanos { }; now.doubleValue = roll?.let { (p, at) -> p + (System.nanoTime() - at) / 1e9 } ?: 0.0; if (roll == null) delay(200) } }
            Box(Modifier.fillMaxWidth().fillMaxHeight(.5f).background(Brush.verticalGradient(listOf(Color.Black.copy(alpha = .6f), Color.Transparent)))) { Rolling(words, { now.doubleValue }, Modifier.fillMaxSize().safeDrawingPadding().padding(top = 60.dp, start = 14.dp, end = 14.dp), Color.White, Color(0xFFFFD23F), Color.White.copy(alpha = .6f)) } }
        Row(Modifier.fillMaxWidth().safeDrawingPadding().padding(8.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) { Round("close", "Disconnect", enabled = film.isEmpty()) { off() }
            if (film.isNotEmpty()) Row(Modifier.clip(CircleShape).background(Color.Black.copy(alpha = .55f)).padding(horizontal = 14.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) { Box(Modifier.size(10.dp).clip(CircleShape).background(Color(0xFFFF4D5E))); Text("Filming", Modifier.padding(start = 8.dp), color = Color.White) }
            if (stage == "on") Round("flip", "Other camera", enabled = film.isEmpty()) { front = !front } else Spacer(Modifier.size(48.dp)) }
        Column(Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(18.dp).widthIn(max = 480.dp), Arrangement.spacedBy(10.dp)) {
            val say = text.ifEmpty { if (stage == "scan") "Point the phone at the code on the computer's screen." else if (share >= 0) "Sending the video. Keep Varikal open." else if (film.isNotEmpty()) "" else "Connected. Set the phone up, then press Record on the computer." }
            if (say.isNotEmpty()) Card(Modifier.fillMaxWidth(), 14.dp) { Text(say); if (share >= 0) Bar(share) }
            if (stage == "on" && film.isEmpty() && share < 0) { val clip = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { u: Uri? -> val l = link; if (u != null && l != null) ui.launch { try { withContext(Dispatchers.IO) { val size = c.contentResolver.openAssetFileDescriptor(u, "r")!!.use { it.length }; c.contentResolver.openInputStream(u)!!.use { i -> l.clip(s.store.nameOf(u), size, i) { share = it } } }; s.say("The video is on your computer.") } catch (_: Exception) { s.say("The video could not be sent. Try again.") }; share = -1.0 } }
                Press("Send a video from the gallery", Modifier.fillMaxWidth(), "film") { clip.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.VideoOnly)) } } } }
}
