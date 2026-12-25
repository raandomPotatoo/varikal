package app.varikal.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.ContentValues
import android.content.Context
import android.provider.MediaStore
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.varikal.core.*
import app.varikal.media.Export
import app.varikal.media.SaveOptions
import java.io.File
import kotlin.math.max

/** Rules of the sites that matter, and first words for the post. */
object Post {
    val KINDS = linkedMapOf("gallery" to "Just save", "reel" to "Reel", "short" to "Short", "long" to "YouTube")
    const val TITLE = 100; const val TEXT = 5000; const val TAGS = 500

    fun checks(kind: String, w: Int, h: Int, sec: Double): List<Pair<Boolean, String>> = when (kind) {
        "short" -> listOfNotNull((w <= h) to if (w <= h) "The shape is right for a Short." else "A Short must be upright or square. Choose 9:16 below.",
            (sec <= 180) to if (sec <= 180) "${sec.toInt()} seconds fits; Shorts may be up to 3 minutes." else "${sec.toInt()} seconds is too long. Shorts may be up to 3 minutes, so choose a part below.",
            if (sec > 60 && sec <= 180) false to "Over 1 minute, YouTube blocks a Short that gets a copyright claim. For a song you do not own, keep it under 1 minute or upload it as a normal video." else null)
        "reel" -> listOf((w * 16 == h * 9) to if (w * 16 == h * 9) "The shape fills the screen." else "A Reel looks best at 9:16. Choose it below.",
            (sec <= 180) to if (sec <= 180) "${sec.toInt()} seconds fits." else "${sec.toInt()} seconds is long. Instagram shows Reels of up to 3 minutes to new people.")
        "long" -> listOf((w > h || sec > 180) to if (w > h || sec > 180) "This will be a normal video." else "Upright or square videos of up to 3 minutes always become Shorts. Choose 16:9 below for a normal video.")
        else -> emptyList()
    }

    fun draft(kind: String, name: String, language: String, cues: List<Cue>): Triple<String, String, String> {
        val lang = LANGUAGES[language].orEmpty(); val mix = mapOf("ml" to "manglish", "ta" to "tanglish", "hi" to "hinglish")[language] ?: "lyrics"; val low = lang.lowercase()
        val lines = cues.map { it.text.replace('\n', ' ') }; val words = if (kind == "long") lines.joinToString("\n") else lines.firstOrNull().orEmpty()
        val marks = "#${low}song #$mix #lyrics" + when (kind) { "short" -> " #shorts"; "reel" -> " #reels"; else -> "" }
        return Triple("$name | $lang lyrics in English letters".take(TITLE), ("$name, sung in $lang with the words in English letters.\n\n" + (if (words.isNotEmpty()) "Lyrics:\n$words\n\n" else "") + marks).take(TEXT), "$low song, $low lyrics, $mix lyrics, lyrics video".take(TAGS))
    }
}

@Composable
fun Publish(s: Studio) {
    val c = LocalContext.current; val p = s.project; val (w0, h0) = p.canvas(s.info)
    var kind by remember { mutableStateOf("gallery") }; var frame by remember { mutableStateOf(p.frame) }; val lo = max(0.0, p.shots.minOfOrNull { it.offset } ?: 0.0)
    var from by remember { mutableDoubleStateOf(lo) }; var to by remember { mutableDoubleStateOf(s.length) }; var sharp by remember { mutableStateOf(true) }; var loud by remember { mutableStateOf(true) }; var quality by remember { mutableStateOf("master") }
    val (w, h) = p.canvas(s.info, frame); val sec = (to - from) / p.fx.rate; var made by remember { mutableStateOf<File?>(null) }; var kept by remember { mutableStateOf(false) }
    val first = remember(kind) { Post.draft(kind, s.name, p.language, p.cues) }; var title by remember(kind) { mutableStateOf(first.first) }; var text by remember(kind) { mutableStateOf(first.second) }; var tags by remember(kind) { mutableStateOf(first.third) }
    fun copy(x: String, what: String) { c.getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText(what, x)); if (android.os.Build.VERSION.SDK_INT < 33) s.say("$what copied.") }
    BackHandler { s.place = Place.EDITOR }
    Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
        Row(Modifier.padding(6.dp), verticalAlignment = Alignment.CenterVertically) { Round("back", "Back to the project", flat = true) { s.place = Place.EDITOR }; Title("Save and publish", Modifier.weight(1f).padding(start = 6.dp), 20.sp); Round("help", "Help with publishing", flat = true) { s.help = "Publish"; s.place = Place.HELP } }
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) { Column(Modifier.widthIn(max = 620.dp).padding(horizontal = 18.dp).padding(bottom = 24.dp), Arrangement.spacedBy(14.dp)) {
            Segments(Post.KINDS, kind) { k -> kind = k; made = null; frame = when (k) { "reel", "short" -> if (w0 > h0) p.frame.copy(shape = "9:16") else p.frame; "long" -> if (w0 <= h0) p.frame.copy(shape = "16:9", fill = "blur") else p.frame; else -> p.frame } }
            Card(Modifier.fillMaxWidth()) {
                for ((ok, t) in Post.checks(kind, w, h, sec)) Row { Icon(if (ok) "check" else "help", 20.dp, if (ok) look.good else look.check); Text(t, Modifier.padding(start = 10.dp), fontSize = 14.sp) }
                Head("Shape"); Segments(linkedMapOf("original" to "Same", "9:16" to "9:16", "4:5" to "4:5", "1:1" to "1:1", "16:9" to "16:9"), frame.shape) { frame = frame.copy(shape = it); made = null }
                if ((w to h) != (s.info?.let { p.shots.firstOrNull()?.turned(it.width, it.height) } ?: (w to h))) Segments(linkedMapOf("crop" to "Fill", "blur" to "Blurred sides", "black" to "Black sides"), frame.fill) { frame = frame.copy(fill = it); made = null }
                Head("Part"); Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { Seconds("From, in seconds", from, Modifier.weight(1f)) { from = it.coerceIn(lo, to - .5); made = null }; Seconds("To", to, Modifier.weight(1f)) { to = it.coerceIn(from + .5, s.length); made = null } }
                s.marked?.let { (a, b) -> Press("Use the marked part", tip = "The part you marked in the timeline") { from = max(lo, a); to = b; made = null } }
                if (kind == "gallery") { Head("Quality"); Segments(Export.QUALITIES.mapValues { it.value.first }, quality) { quality = it; made = null }; Note(Export.QUALITIES.getValue(quality).second) }
                else { if (kind != "reel") Tick("Enlarge for better quality", sharp, tip = "Saves at 1440 pixels on the shorter side, which YouTube tends to encode better. Takes longer.") { sharp = it; made = null }
                    Tick("Set the loudness", loud, tip = "Brings the sound to −14 LUFS. The sites turn loud videos down, and quiet ones stay quiet.") { loud = it; made = null } } }
            if (kind != "gallery") Card(Modifier.fillMaxWidth()) {
                for ((name, value, most) in listOfNotNull(if (kind != "reel") Triple("Title", title, Post.TITLE) else null, Triple("Description", text, Post.TEXT), if (kind != "reel") Triple("Tags", tags, Post.TAGS) else null)) {
                    Row(verticalAlignment = Alignment.CenterVertically) { Head(name, Modifier.weight(1f)); Note("${value.length} of $most", color = if (value.length > most) look.check else look.muted); Round("copy", "Copy the ${name.lowercase()}", flat = true) { copy(value, name) } }
                    Field(value, name, lines = if (name == "Description") 4 else 1) { when (name) { "Title" -> title = it; "Tags" -> tags = it; else -> text = it } } } }
            val f = made
            if (f == null) Press("Make the video", Modifier.fillMaxWidth(), "film", main = true, enabled = !s.busy) {
                val q = s.copy().also { it.frame = frame }
                s.save(q, SaveOptions(when (kind) { "gallery" -> quality; "reel" -> "instagram"; else -> "youtube" }, from, to, if (sharp && kind in setOf("long", "short")) 1440 else 0, if (loud && kind != "gallery") -14.0 else null)) { made = it; kept = false; s.say("The video is ready.") } }
            else { Text("Ready: ${f.length() / 1_000_000 + 1} MB", color = look.good)
                Press(if (kept) "Saved in your gallery" else "Save to the gallery", Modifier.fillMaxWidth(), if (kept) "check" else "down", main = !kept, enabled = !kept && !s.busy) { s.run("Saving to the gallery", { keep(c, f) }) { kept = true; s.say("Saved in Movies, Varikal.") } }
                Press(when (kind) { "reel" -> "Open Instagram"; "short", "long" -> "Open YouTube"; else -> "Share" }, Modifier.fillMaxWidth(), "share") {
                    if (kind != "gallery") copy(if (kind == "reel") text else title, if (kind == "reel") "Description" else "Title"); share(c, f, "video/mp4", app = when (kind) { "reel" -> "com.instagram.android"; "gallery" -> ""; else -> "com.google.android.youtube" }) }
                if (kind != "gallery") Note(if (kind == "reel") "The description is copied, ready to paste." else "The title is copied, ready to paste. Come back here to copy the description and tags.") }
        } }
    }
}

/** Puts a finished video where the gallery finds it. No permission is needed for one's own files. */
private fun keep(c: Context, f: File) {
    val r = c.contentResolver; val v = ContentValues().apply { put(MediaStore.Video.Media.DISPLAY_NAME, f.name); put(MediaStore.Video.Media.MIME_TYPE, "video/mp4"); put(MediaStore.Video.Media.RELATIVE_PATH, "Movies/Varikal"); put(MediaStore.Video.Media.IS_PENDING, 1) }
    val u = r.insert(MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), v) ?: throw app.varikal.media.MediaProblem("The gallery could not take the video. Use Share instead.")
    try { r.openOutputStream(u)!!.use { o -> f.inputStream().use { it.copyTo(o) } }; r.update(u, ContentValues().apply { put(MediaStore.Video.Media.IS_PENDING, 0) }, null, null) } catch (e: Exception) { r.delete(u, null, null); throw e }
}
