package app.varikal.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import app.varikal.R
import app.varikal.core.LANGUAGES
import app.varikal.speech.Model
import kotlinx.coroutines.delay
import java.io.File

fun share(c: Context, f: File, kind: String, text: String = "", app: String = "") {
    val uri = FileProvider.getUriForFile(c, "${c.packageName}.files", f)
    val i = Intent(Intent.ACTION_SEND).setType(kind).putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    if (text.isNotEmpty()) i.putExtra(Intent.EXTRA_TEXT, text)
    i.clipData = android.content.ClipData.newRawUri("", uri)
    val direct = if (app.isNotEmpty()) Intent(i).setPackage(app).takeIf { it.resolveActivity(c.packageManager) != null } else null
    c.startActivity(direct ?: Intent.createChooser(i, null))
}

@Composable
fun Main(s: Studio) = Theme(s.dark) {
    val night = look.night; val activity = androidx.activity.compose.LocalActivity.current
    LaunchedEffect(night) { activity?.window?.let { w -> androidx.core.view.WindowCompat.getInsetsController(w, w.decorView).run { isAppearanceLightStatusBars = !night; isAppearanceLightNavigationBars = !night } } }
    CompositionLocalProvider(LocalTell provides { s.say(it) }) {
        Box(Modifier.fillMaxSize().page()) {
            when (s.place) { Place.HOME -> Home(s); Place.EDITOR -> Editor(s); Place.SING -> Sing(s); Place.PUBLISH -> Publish(s); Place.HELP -> Help(s); Place.CONNECT -> Connect(s) }
            s.work?.let { Working(it) }
            Told(s, Modifier.align(Alignment.TopCenter))
        }
        s.shared?.let { uri -> Language("Which language is it sung in?", { s.shared = null }) { s.shared = null; if (s.folder != null) leave(s); s.make(uri, it) } }
        s.question?.let { q -> Ask(q.title, q.text, q.yes, q.no, { s.question = null }) { s.question = null; q.act() } }
        s.trouble?.let { t -> AlertDialog({ s.trouble = null }, { Press("All right", main = true) { s.trouble = null } }, title = { Title("Something went wrong", size = 19.sp) }, text = { Text(t) }, containerColor = look.float, shape = RoundedCornerShape(26.dp)) }
    }
}

@Composable
fun Ask(title: String, text: String, yes: String, no: String, close: () -> Unit, act: () -> Unit) =
    AlertDialog(close, { Press(yes, main = true, act = act) }, dismissButton = { Press(no, act = close) }, title = { Title(title, size = 19.sp) }, text = { Text(text) }, containerColor = look.float, shape = RoundedCornerShape(26.dp))

/** A short message that leaves by itself. */
@Composable
private fun Told(s: Studio, modifier: Modifier) {
    LaunchedEffect(s.told) { if (s.notice != null) { delay(2500L + (s.notice?.length ?: 0) * 45L); s.hush() } }
    var last by remember { mutableStateOf("") }; s.notice?.let { last = it }
    AnimatedVisibility(s.notice != null, modifier.statusBarsPadding().padding(12.dp), fadeIn(), fadeOut()) {
        Box(Modifier.raised(18.dp, 7.dp, look.float, look.float).clickable(onClickLabel = "close this message") { s.hush() }.widthIn(max = 460.dp).padding(horizontal = 18.dp, vertical = 13.dp).semantics { liveRegion = LiveRegionMode.Polite }) { Text(last, fontSize = 14.5.sp) } }
}

@Composable
private fun Working(w: Work) {
    BackHandler { }
    Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = .35f)).clickable(remember { androidx.compose.foundation.interaction.MutableInteractionSource() }, null) { }, Alignment.Center) {
        Column(Modifier.widthIn(max = 420.dp).padding(24.dp).fillMaxWidth().clip(RoundedCornerShape(24.dp)).background(look.float).padding(22.dp), Arrangement.spacedBy(12.dp)) { Title(w.title, size = 19.sp); Bar(w.share); Row { Note(w.note.ifEmpty { "One moment" }, Modifier.weight(1f)); if (w.share >= 0) Note("${(w.share * 100).toInt()} %") }; Press("Stop", Modifier.align(Alignment.End)) { w.stop() } } }
}

@Composable
fun Language(title: String, close: () -> Unit, act: (String) -> Unit) = Sheet(title, close) { Note("The words will be written in English letters, as they are sung. Nothing is translated."); for ((k, v) in LANGUAGES) Press(v, Modifier.fillMaxWidth()) { act(k) } }

// ---------------------------------------------------------------- the first screen
@Composable
fun Home(s: Studio) {
    var settings by remember { mutableStateOf(false) }; var picked by remember { mutableStateOf<Uri?>(null) }; var about by remember { mutableStateOf<Store.Entry?>(null) }; var from by remember { mutableStateOf(false) }
    val video = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { picked = it }; val file = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { picked = it }
    LaunchedEffect(Unit) { s.refresh() }
    LazyVerticalGrid(GridCells.Adaptive(158.dp), Modifier.fillMaxSize(), contentPadding = WindowInsets.safeDrawing.add(WindowInsets(18.dp, 8.dp, 18.dp, 28.dp)).asPaddingValues(), horizontalArrangement = Arrangement.spacedBy(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        val whole: androidx.compose.foundation.lazy.grid.LazyGridItemSpanScope.() -> GridItemSpan = { GridItemSpan(maxLineSpan) }
        item(span = whole) { Row(verticalAlignment = Alignment.CenterVertically) { Image(painterResource(R.drawable.logo), null, Modifier.size(44.dp).clip(RoundedCornerShape(12.dp))); Title("Varikal", Modifier.weight(1f).padding(start = 12.dp), 26.sp); Round("help", "Help", flat = true) { s.place = Place.HELP }; Round("more", "Settings", flat = true) { settings = true } } }
        item(span = whole) { BoxWithConstraints { val wide = maxWidth > 620.dp
            @Composable fun start(m: Modifier) = Card(m, 20.dp) { Title("Put lyrics on a video", size = 21.sp); Note("Malayalam, Tamil and Hindi songs, with the words in English letters."); Press("New project", Modifier.fillMaxWidth(), "add", main = true, enabled = !s.busy) { from = true } }
            @Composable fun pc(m: Modifier) = Card(m, 20.dp) { Row(verticalAlignment = Alignment.CenterVertically) { Icon("computer", 26.dp, look.accent); Title("Varikal on your PC", Modifier.padding(start = 10.dp), 17.sp) }; Note("Use this phone as its camera, over Wi-Fi or a USB cable."); Press("Connect to PC", Modifier.fillMaxWidth(), "link") { s.place = Place.CONNECT } }
            if (wide) Row(Modifier.height(IntrinsicSize.Min), Arrangement.spacedBy(16.dp)) { start(Modifier.weight(1.3f).fillMaxHeight()); pc(Modifier.weight(1f).fillMaxHeight()) } else Column(verticalArrangement = Arrangement.spacedBy(16.dp)) { start(Modifier.fillMaxWidth()); pc(Modifier.fillMaxWidth()) } } }
        item(span = whole) { Head("Your projects", Modifier.padding(top = 6.dp)) }
        if (s.projects.isEmpty()) item(span = whole) { Column(verticalArrangement = Arrangement.spacedBy(10.dp)) { Note("Nothing here yet. Try the practice song first: it is short, and everything can be tried on it."); Press("Open the practice song", icon = "play") { s.practice("ml") } } }
        items(s.projects, { it.folder.name }) { e -> Column(Modifier.raised(20.dp, 6.dp, look.cardTop, look.cardBottom).clickable(onClickLabel = "open") { s.open(e.folder) }.padding(9.dp)) {
            val b = remember(e.picture, e.changed, e.picture?.lastModified()) { e.picture?.let { android.graphics.BitmapFactory.decodeFile(it.path)?.asImageBitmap() } }
            Box(Modifier.fillMaxWidth().aspectRatio(1.05f).clip(RoundedCornerShape(14.dp)).background(look.captionInk), Alignment.Center) { if (b != null) Image(b, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) else Icon("music", 34.dp, Color.White.copy(alpha = .7f)) }
            Row(verticalAlignment = Alignment.CenterVertically) { Column(Modifier.weight(1f).padding(start = 5.dp, top = 4.dp)) { Ellipsis(e.name); Text(android.text.format.DateUtils.getRelativeTimeSpanString(e.changed).toString(), fontSize = 12.sp, color = look.muted) }; Round("more", "More about ${e.name}", flat = true, size = 44.dp) { about = e } } } }
    }
    if (from) Sheet("Start with", { from = false }) { Press("A video from this phone", Modifier.fillMaxWidth(), "film", main = true) { from = false; video.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.VideoOnly)) }
        Press("A song or any other file", Modifier.fillMaxWidth(), "music") { from = false; file.launch(arrayOf("audio/*", "video/*")) }; Press("The practice song", Modifier.fillMaxWidth(), "help") { from = false; s.practice("ml") }; Note("Your own file is copied into the project and never changed.") }
    picked?.let { u -> Language("Which language is it sung in?", { picked = null }) { picked = null; s.make(u, it) } }
    about?.let { e -> var name by remember(e) { mutableStateOf(e.name) }; var sure by remember(e) { mutableStateOf(false) }
        Sheet(e.name, { about = null }) { Field(name, "Name", done = { s.store.rename(e.folder, name); s.refresh(); about = null }) { name = it }
            Press("Keep this name", Modifier.fillMaxWidth(), enabled = name != e.name) { s.store.rename(e.folder, name); s.refresh(); about = null }
            Press("Make a copy", Modifier.fillMaxWidth(), "copy") { about = null; s.run("Copying the project", { s.store.copy(e.folder) }) { s.refresh() } }
            Press(if (sure) "Yes, delete it for good" else "Delete", Modifier.fillMaxWidth(), "trash", main = sure, hue = Hue.PINK) { if (sure) { s.store.delete(e.folder); s.refresh(); about = null } else sure = true }
            if (sure) Note("The project, its recordings and its copy of the video are deleted. Videos you saved to your gallery stay.") } }
    if (settings) Settings(s) { settings = false }
}

@Composable
private fun Settings(s: Studio, close: () -> Unit) {
    val c = LocalContext.current; var n by remember { mutableIntStateOf(0) }; var rights by remember { mutableStateOf(false) }
    Sheet("Settings", close) {
        Head("Appearance"); Segments(linkedMapOf("auto" to "Like the phone", "light" to "Light", "dark" to "Dark"), s.dark) { s.theme(it) }
        Head("Listening files"); n
        for (m in Model.entries) Row(verticalAlignment = Alignment.CenterVertically) { Column(Modifier.weight(1f)) { Text(m.about, fontSize = 14.5.sp); Note("${m.bytes / 1_000_000} MB, " + if (s.models.here(m)) "on this phone" else "not downloaded") }
            if (s.models.here(m)) Press("Remove") { s.models.remove(m); n++ } else Press("Get", enabled = !s.busy) { close(); s.need(m) { s.say("Ready to use.") } } }
        Head("Your privacy"); Note("Songs, videos and lyrics stay on this phone. Varikal has no accounts and no ads, and collects nothing. The internet is only used to fetch the listening files above, and your own network when you connect to your PC.")
        Head("About"); Note("Varikal ${app.varikal.BuildConfig.VERSION_NAME}"); Press("Licences", Modifier.fillMaxWidth()) { rights = !rights }
        if (rights) { val text = remember { c.assets.open("licences.txt").reader().use { it.readText() } }; Text(text, fontSize = 12.sp, lineHeight = 17.sp) } }
}
