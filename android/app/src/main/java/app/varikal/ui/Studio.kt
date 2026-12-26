package app.varikal.ui

import android.app.Application
import android.content.Context
import android.media.AudioDeviceInfo
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import app.varikal.audio.Kitchen
import app.varikal.audio.MemPcm
import app.varikal.audio.Pcm
import app.varikal.audio.mono
import app.varikal.audio.peaks
import app.varikal.core.*
import app.varikal.media.*
import app.varikal.render.CaptionPainter
import app.varikal.render.Fonts
import app.varikal.speech.*
import kotlinx.coroutines.*
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

enum class Place { HOME, EDITOR, SING, PUBLISH, HELP, CONNECT }

/** Something slow that is going on, with a way to stop it. */
class Work(val title: String) {
    var share by mutableDoubleStateOf(-1.0)
    var note by mutableStateOf("")
    internal var job: Job? = null
    fun stop() { job?.cancel(); note = "Stopping" }
}

class Question(val title: String, val text: String, val yes: String, val no: String = "Not now", val act: () -> Unit)

internal fun json(v: Any?): JsonElement = when (v) {
    is Boolean -> JsonPrimitive(v); is Number -> JsonPrimitive(v); is JsonElement -> v
    is List<*> -> JsonArray(v.map { json(it) }); is Map<*, *> -> JsonObject(v.entries.associate { "${it.key}" to json(it.value) }); else -> JsonPrimitive("$v")
}
internal inline fun <reified T> T.with(values: Map<String, Any?>): T {
    val s = kotlinx.serialization.serializer<T>()
    return JSON.decodeFromJsonElement(s, JsonObject(JSON.encodeToJsonElement(s, this).jsonObject + values.mapValues { json(it.value) }))
}

/** Everything the screens share: the open project, its history, what is chosen, and what is going on. */
class Studio(app: Application) : AndroidViewModel(app) {
    val context: Context get() = getApplication()
    val prefs = app.getSharedPreferences("settings", Context.MODE_PRIVATE)
    val store = Store(app)
    val models = Models(File(app.filesDir, "models"))
    val decoder = Decoder(File(app.cacheDir, "sound")).also { it.watch = { v -> if (cooking >= 0 && (v - cooking > .02 || v < cooking)) cooking = v } }
    val kitchen = Kitchen(File(app.cacheDir, "kitchen")) { decoder.get(it) }
    val fontFolder = File(app.filesDir, "fonts").apply { mkdirs() }
    var fonts = Fonts(app.assets, fontFolder)
    val painter get() = CaptionPainter(fonts)
    val player = Player()
    /** Why the picture cannot be shown, if it cannot. */
    var unseen by mutableStateOf<String?>(null); private set
    val view: Screen by lazy { Screen(painter, player).also { made = true; it.troubled = { t -> unseen = t } } }
    private var made = false

    // --- where we are
    var place by mutableStateOf(Place.HOME)
    var shared by mutableStateOf<Uri?>(null)        // a video another app has handed over
    var help by mutableStateOf("")                  // the guide that is open
    var guide by mutableStateOf<Pair<String, Int>?>(null)       // the step being shown in the editor
    var tab by mutableStateOf("")
    var dark by mutableStateOf(prefs.getString("theme", "auto")!!)
        private set
    fun theme(v: String) { dark = v; prefs.edit().putString("theme", v).apply() }

    // --- the project
    var folder: File? = null; private set
    var name by mutableStateOf("")
    /** Whatever reads this on screen is drawn again when it changes. */
    var project = Project(); get() { rev; return field } private set
    var info: Info? = null; get() { rev; return field } private set
    var rev by mutableIntStateOf(0); private set            // goes up with every change; screens read it to stay true
    var selected by mutableStateOf<Set<String>>(emptySet())
    var word by mutableIntStateOf(-1)
    var clip by mutableStateOf("")
    var marks by mutableStateOf<Pair<Double?, Double?>>(null to null)
    var ripple by mutableStateOf(prefs.getBoolean("ripple", false)); private set
    var snap by mutableStateOf(prefs.getBoolean("snap", true)); private set
    var follow by mutableStateOf(true)
    var onlySelected by mutableStateOf(false)
    var fxTrack by mutableStateOf("")
    var solo by mutableStateOf(""); private set             // the only sound being heard, while singing
    fun ripple(v: Boolean) { ripple = v; prefs.edit().putBoolean("ripple", v).apply() }
    fun snap(v: Boolean) { snap = v; prefs.edit().putBoolean("snap", v).apply() }

    var notice by mutableStateOf<String?>(null); private set
    var told by mutableIntStateOf(0); private set
    fun say(text: String) { notice = text; told++ }
    fun hush() { notice = null }
    var question by mutableStateOf<Question?>(null)
    var trouble by mutableStateOf<String?>(null)
    var work by mutableStateOf<Work?>(null); private set
    var cooking by mutableDoubleStateOf(-1.0); private set       // the sound is being prepared; below 0 is ready
    var projects by mutableStateOf(emptyList<Store.Entry>()); private set

    val length: Double get() { rev; return project.length(info) }
    val hasSound: Boolean get() { val s = project.sung(); return info != null && s != null && (s.path.isNotEmpty() || info!!.hasAudio) }
    val busy get() = work != null

    init {
        player.ended = { ended++ }
        viewModelScope.launch(Dispatchers.IO) { decoder.tidy(); kitchen.tidy(); File(app.cacheDir, "share").listFiles()?.filter { it.lastModified() < System.currentTimeMillis() - 86_400_000 }?.forEach { it.delete() } }
        refresh()
    }
    var ended by mutableIntStateOf(0); private set
    fun refresh() { viewModelScope.launch { projects = withContext(Dispatchers.IO) { store.list() } } }

    override fun onCleared() { player.close(); if (made) view.close() }

    // --- slow things
    /** Does something slow away from the screen. Only one at a time. */
    fun <T> run(title: String, act: (Work) -> T, done: (T) -> Unit = {}) {
        if (work != null) { say("Wait until “${work!!.title}” is done, or stop it."); return }
        val w = Work(title); work = w
        w.job = viewModelScope.launch {
            try {
                val r = runInterruptible(Dispatchers.Default) { act(w) }
                work = null; done(r)
            } catch (e: CancellationException) { say("Stopped."); throw e
            } catch (e: Exception) { trouble = plain(e)
            } catch (e: OutOfMemoryError) { trouble = "The phone ran out of memory for this. Close other apps and try again, or use a shorter song."
            } finally { if (work === w) work = null }
        }
    }

    private fun plain(e: Exception): String = when (e) {
        is MediaProblem, is ModelProblem -> e.message!!
        is java.io.IOException -> if (context.filesDir.usableSpace < 50_000_000) "There is no free space left on the phone." else "A file could not be read or written. Try again."
        is ai.onnxruntime.OrtException -> "The listening stopped. The phone may be short of memory: close other apps and try again."
        else -> "That did not work: ${e.message ?: e.javaClass.simpleName}."
    }

    private fun step(w: Work, note: String, from: Double = 0.0, to: Double = 1.0): (Double) -> Unit = { if (Thread.interrupted()) throw InterruptedException(); w.note = note; w.share = from + (to - from) * it }

    // --- opening and saving
    fun make(uri: Uri, language: String) = run("Opening the video", { w ->
        val f = store.make(store.nameOf(uri).substringBeforeLast('.').ifEmpty { "Song" })
        try {
            val media = store.bring(uri, f, step(w, "Copying it into the project"))
            f to fresh(media, language)
        } catch (e: Throwable) { store.delete(f); throw e }
    }) { (f, p) -> store.save(f, p.toJson()); show(f, p); say("Now add the lyrics.") ; tab = "Words" }

    private fun fresh(media: File, language: String): Project {
        val i = Probe.info(media.path)
        if (i.image) throw MediaProblem("Start with a video or a song. Photos can be added afterwards.")
        return Project(media.path, language).apply {
            if (i.hasVideo) shots[0].end = i.duration else shots.clear()
            if (i.hasAudio) sounds[0].end = i.duration else sounds.clear()
        }
    }

    fun open(f: File) {
        try { show(f, store.load(f)) } catch (e: Exception) { trouble = "This project could not be opened. Its file is damaged." }
    }

    private fun show(f: File, p: Project) {
        close()
        folder = f; name = store.nameOf(f); project = p; info = Probe.infoOrNull(p.video)
        past.clear(); future.clear(); selected = emptySet(); clip = ""; marks = null to null; fxTrack = ""; solo = ""; tab = ""; onlySelected = false
        player.seek(0.0)
        place = Place.EDITOR
        view.reopen(); changed(false)
        if (info == null) trouble = "The video of this project is no longer there."
    }

    /** Keeps a small picture of the project for the list. */
    private fun portrait(f: File) {
        if (info?.hasVideo == true && made) view.picture(copy(), min(player.position + .3, length / 2), 360, max(2, project.canvas(info).let { (w, h) -> 360 * h / max(1, w) }.coerceAtMost(640))) { b ->
            try { val part = File(f, "picture.part"); part.outputStream().use { b.compress(android.graphics.Bitmap.CompressFormat.JPEG, 80, it) }; part.renameTo(File(f, "picture.jpg")) }          // the list never sees half a picture
            catch (_: java.io.IOException) {}
            viewModelScope.launch { refresh() }
        }
    }

    /** Leaves the project, with everything saved. */
    fun close() {
        player.pause(); tapping = null
        flush()
        val f = folder ?: return
        portrait(f)
        folder = null; refresh()
    }

    fun rename(n: String) { val f = folder ?: return; store.rename(f, n); name = store.nameOf(f) }

    private var saving: Job? = null
    private fun saveSoon() { saving?.cancel(); val f = folder ?: return; saving = viewModelScope.launch { delay(700); val j = project.toJson(); withContext(Dispatchers.IO) { write(f, j) } } }
    fun flush() { saving?.cancel(); folder?.let { write(it, project.toJson()) } }
    /** The app is leaving the screen, and may not come back. */
    fun away() { player.pause(); flush(); folder?.let { portrait(it) } }
    private fun write(f: File, j: String) = try { synchronized(store) { store.save(f, j) } } catch (_: java.io.IOException) { say("The project could not be saved. Is the phone full?") }

    fun copy(): Project = Project.fromJson(project.toJson())

    // --- changes and their history
    private class Past(val label: String, val json: String, val key: String, var at: Long)
    private val past = ArrayDeque<Past>(); private val future = ArrayDeque<Past>()
    private var base: Past? = null                  // while a finger is dragging
    val canUndo: Boolean get() { rev; return past.isNotEmpty() }
    val canRedo: Boolean get() { rev; return future.isNotEmpty() }
    val dragging get() = base != null

    /** Makes one change that can be undone. Changes with the same [key] in quick succession become one. */
    fun edit(label: String, key: String = "", change: (Project) -> Unit) {
        val old = project; val before = old.toJson()
        project = Project.fromJson(before)              // a new one every time: a screen only draws again what is not the same object
        change(project)
        if (project.toJson() == before) { project = old; return }
        val now = System.currentTimeMillis(); val last = past.lastOrNull()
        if (key.isNotEmpty() && last != null && last.key == key && now - last.at < 1500) last.at = now
        else remember(Past(label, before, key, now))
        changed()
    }
    private fun remember(p: Past) { past += p; if (past.size > 200) past.removeFirst(); future.clear() }

    fun begin(label: String) { base = Past(label, project.toJson(), "", 0) }
    /** During a drag: starts again from how things were, and applies the whole movement so far. */
    fun <T> live(change: (Project) -> T): T { project = Project.fromJson(base!!.json); val r = change(project); changed(false); return r }
    fun finish(keep: Boolean = true) {
        val b = base ?: return; base = null
        if (!keep) project = Project.fromJson(b.json)
        project.sort()
        if (project.toJson() != b.json) { remember(b); changed() } else changed(false)
    }

    fun undo() = swap(past, future, "Undone")
    fun redo() = swap(future, past, "Done again")
    private fun swap(from: ArrayDeque<Past>, to: ArrayDeque<Past>, what: String) {
        if (base != null) return
        val p = from.removeLastOrNull() ?: return
        to += Past(p.label, project.toJson(), "", 0)
        val video = project.video
        project = Project.fromJson(p.json)
        if (project.video != video) info = Probe.infoOrNull(project.video)
        say("$what: ${p.label.lowercase()}")
        changed()
    }

    private var heard = ""; private var cook: Job? = null; private var pcm: Pcm? = null

    private fun changed(save: Boolean = true) {
        rev++
        selected = selected.filter { id -> project.cues.any { it.id == id } }.toSet()
        if (clip.isNotEmpty() && project.piece(clip) == null) clip = ""
        view.show(copy())
        if (base != null) return
        if (save) saveSoon()
        listen()
    }

    /** Prepares the project's sound again when something about it has changed. */
    private fun listen(now: Boolean = false) {
        val p = copy(); val long = length
        if (solo.isNotEmpty()) p.sounds = p.sounds.filter { it.track == solo }.onEach { it.muted = false }.toMutableList()
        val fx = if (solo.isNotEmpty()) AudioFx() else p.fx
        if (solo.isNotEmpty()) p.fx = fx
        val key = listOf(p.video, long, p.sounds, p.trackFx, fx.enabled, fx.tempo, fx.pitch, fx.character, fx.denoise, fx.deess, fx.pops).toString()
        if (key == heard) { player.use(pcm, fx, long); return }
        cook?.cancel()
        if (pcm == null) player.use(null, fx, long)         // the timeline moves at once, and the sound joins when it is ready
        cook = viewModelScope.launch {
            if (!now) delay(220)
            cooking = 0.0
            try {
                val made = runInterruptible(Dispatchers.Default) { kitchen.sound(p, long) { if (Thread.interrupted()) throw InterruptedException(); if (it - cooking > .02 || it < cooking) cooking = it } }
                pcm = made; heard = key; player.use(made, fx, long)
            } catch (e: CancellationException) { throw e
            } catch (e: Exception) { say(plain(e))
            } finally { if (isActive) cooking = -1.0 }
        }
    }
    val ready get() = cooking < 0

    /** Hears one sound alone, or everything again. */
    fun alone(track: String) { if (solo != track) { solo = track; listen(true) } }

    /** The sound's shape for the timeline: the loudest of every 1/200 second of a file. */
    private val shapes = ConcurrentHashMap<String, FloatArray>()
    var shaped by mutableIntStateOf(0); private set
    private val shaping = ConcurrentHashMap.newKeySet<String>()
    fun shape(path: String): FloatArray? = shapes[path] ?: run {
        if (shaping.add(path)) viewModelScope.launch { try { withContext(Dispatchers.Default) { decoder.get(path)?.peaks() }?.let { shapes[path] = it; shaped++ } } catch (e: Exception) { if (e is CancellationException) throw e } }
        null
    }
    fun fileLength(x: Piece): Double = Probe.infoOrNull(project.fileOf(x))?.let { if (it.image) 36_000.0 else it.duration } ?: x.end

    // --- captions
    fun select(ids: Set<String>) { selected = ids; word = -1; if (ids.isNotEmpty()) clip = "" }
    fun choose(id: String) { clip = id; if (id.isNotEmpty()) selected = emptySet() }
    val chosen: List<Cue> get() { rev; return project.cues.filter { it.id in selected } }

    private val aim get() = if (onlySelected) chosen else emptyList()
    val style: Style get() { rev; return aim.firstOrNull()?.let { project.style.merged(it.style) } ?: project.style }

    fun style(values: Map<String, Any>, label: String = "Change style", whole: Boolean = false) {
        if (onlySelected && selected.isEmpty() && !whole) { say("Tap a caption in the timeline first, or choose All captions."); return }
        val ids = if (whole) emptySet() else aim.map { it.id }.toSet()
        edit(label, "style" + values.keys.sorted()) { p ->
            if (ids.isEmpty()) p.style = p.style.with(values)
            else { val base = JSON.encodeToJsonElement(Style.serializer(), p.style).jsonObject
                for (c in p.cues) if (c.id in ids) c.style = JsonObject((c.style + values.mapValues { json(it.value) }).filter { (k, v) -> base[k] != v }) }
        }
    }
    fun look(name: String) {
        val plain = JSON.encodeToJsonElement(Style.serializer(), Style()).jsonObject; val look = LOOKS.getValue(name)
        style(plain.filterKeys { it !in LOOK_KEEPS } + look, "Apply $name")
    }
    fun matchOthers() = edit("Match the other captions") { p -> for (c in p.cues) if (c.id in selected) c.style = JsonObject(emptyMap()) }

    fun text(id: String, text: String) { if (text.isNotBlank()) edit("Edit words") { p -> p.cue(id)?.let { if (it.text != text.trim()) { it.setText(text); it.edited = true } } } }

    fun addCue() {
        val t = player.position; val cues = project.cues
        val start = max(t, cues.filter { it.start <= t && t < it.end }.maxOfOrNull { it.end } ?: t)
        val end = min(min(start + 2, length), cues.filter { it.start > start }.minOfOrNull { it.start } ?: length)
        if (end - start < .2) { say("There is no room for a caption here. Move to a gap."); return }
        val c = Cue(mutableListOf(Word("New", start, 0.0), Word("caption", 0.0, 0.0)), start, end, edited = true).apply { retimeEvenly() }
        edit("Add caption") { it.cues += c; it.sort() }; select(setOf(c.id))
    }
    fun splitCue() {
        val t = player.position; val c = chosen.firstOrNull { it.start < t && t < it.end } ?: project.cuesAt(t).firstOrNull()
        val two = c?.let { Segment.split(it.deep(), t) }
        if (two == null) { say("Move the playhead between two words of a caption first."); return }
        edit("Split caption") { p -> p.cues.removeAll { it.id == c.id }; p.cues += two.toList(); p.sort() }; select(setOf(two.second.id))
    }
    fun mergeCues() {
        val all = project.cues; val i = all.indexOfFirst { it.id in selected }
        val some = if (selected.size > 1) chosen else if (i >= 0) all.drop(i).take(2) else emptyList()
        if (some.size < 2) { say("Tap the first of two captions to join."); return }
        val one = Segment.merge(some.map { it.deep() }); val ids = some.map { it.id }.toSet()
        edit("Join captions") { p -> p.cues.removeAll { it.id in ids }; p.cues += one; p.sort() }; select(setOf(one.id))
    }
    fun wordTime(id: String, i: Int, start: Double, end: Double) = edit("Change time", "word$id$i") { p -> p.cue(id)?.let { c -> val w = c.words[i]; w.start = start; w.end = max(start + MIN_WORD, end)
        c.start = min(c.start, w.start); c.end = max(c.end, w.end); c.fitWords() } }

    // --- words and their times
    fun lyrics(text: String) { edit("Lyrics", "lyrics") { it.lyrics = text } }
    fun language(l: String) = edit("Song language") { it.language = l }
    fun english() = edit("Write in English letters") { it.lyrics = Romanizer.text(it.lyrics) }

    /** One line, one caption, spread over the song. For tapping along, or when nothing can be listened to. */
    fun spread() {
        val lines = pairs(project.lyrics); if (lines.isEmpty()) { say("Paste the lyrics first."); return }
        run("Placing the lyrics", { w -> val (words, ends) = Align.roughTimes(voice(copy(), step(w, "Reading the sound")), lines); Segment.build(words, 14, 64, ends) }) { put(it, "Place lyrics"); say("The words are spread over the song. Tap along to time them.") }
    }

    private fun pairs(text: String) = Align.lyricLines(text).map { l -> l.map { w -> if (Romanizer.scriptOf(w) != null) Romanizer.word(w) to w else w to "" } }

    private fun put(cues: List<Cue>, label: String) { edit(label) { it.cues = cues.toMutableList() }; select(emptySet()) }

    /** The voice the lyrics are sung in, on the project's own clock. */
    private fun voice(p: Project, step: (Double) -> Unit): FloatArray {
        val lane = p.sungTrack; p.sounds = p.sounds.filter { it.track == lane }.onEach { it.muted = false }.toMutableList(); p.trackFx = emptyMap()
        val s = kitchen.sound(p, length, false, step) ?: throw MediaProblem("There is no sound in this project to listen to.")
        return s.mono(Align.RATE)
    }

    /** Checks that a large file is there, or asks before fetching it. */
    fun need(m: Model, then: () -> Unit) {
        if (models.here(m)) { then(); return }
        question = Question("One download first", "${m.about}. This needs a file of ${m.bytes / 1_000_000} MB, once. It comes from huggingface.co, a site for speech models, and is checked before use. After that it works without internet, and your song never leaves the phone.",
            "Download") { run("Getting the listening file", { w -> models.fetch(m, stop = { Thread.interrupted() }, step = step(w, "Downloading. Keep Varikal open")) }) { then() } }
    }

    private fun listenTo(p: Project, first: Boolean, w: Work): Triple<Listener, Array<FloatArray>, FloatArray> {
        val alone = first && p.sung()?.name != "Singer"
        val voice = if (alone) split(p, w, .6).let { f -> val q = copy(); val lane = q.sungTrack; q.sounds.filter { it.track == lane }.forEach { it.path = f[q.fileOf(it)] ?: it.path }; voice(q, step(w, "Reading the voice", .6, .65)) } else voice(p, step(w, "Reading the sound", 0.0, .1))
        val from = if (alone) .65 else .1
        w.note = "Opening the listening file"
        val names = context.assets.open("speech/letters.txt").reader().use { Listener.letters(it.readText()) }
        val l = Listener(models.file(Model.LISTEN), names, p.language)
        try { return Triple(l, l.hear(voice, { Thread.interrupted() }, step(w, "Listening to the song", from, .97)), voice) } catch (e: Throwable) { l.close(); throw e }
    }

    fun align(partial: Boolean, first: Boolean) {
        val lines = pairs(project.lyrics)
        if (lines.isEmpty()) { say("Paste the lyrics first."); return }
        if (!hasSound) { say("There is no sound to listen to."); return }
        need(first) { run("Timing the lyrics", { w ->
            val (l, heard, voice) = listenTo(copy(), first, w); val lang = project.language
            val (words, ends, skipped) = l.use { Align.timeLines(Sounds.fold(heard, it.names, lang), lang, voice, lines, partial, first) }
            if (words.isEmpty()) throw MediaProblem("None of these lines were heard in the song. Check the language and the lyrics.")
            Segment.build(words, size().first, size().second, ends) to skipped
        }) { (cues, skipped) -> put(cues, "Time lyrics"); say(if (skipped > 0) "Timed. $skipped lines were not heard and are left out." else "Timed. Press play to check, and correct what is off."); tab = "" } }
    }

    fun transcribe(first: Boolean) {
        if (!hasSound) { say("There is no sound to listen to."); return }
        need(first) { run("Writing down the lyrics", { w ->
            val (l, heard, voice) = listenTo(copy(), first, w)
            val cues = l.use { Listener.captions(heard, it.names, voice, first, size().first, size().second) }
            if (cues.isEmpty()) throw MediaProblem("No words were heard. Is the language right?")
            cues
        }) { cues -> put(cues, "Write down lyrics"); say("Done. Expect to correct some words: tap a caption, then Edit."); tab = "" } }
    }
    private fun need(first: Boolean, then: () -> Unit) = need(Model.LISTEN) { if (first && project.sung()?.name != "Singer") need(Model.SEPARATE, then) else then() }

    var captionSize by mutableStateOf(prefs.getString("captions", "medium")!!); private set
    fun captionSize(v: String) { captionSize = v; prefs.edit().putString("captions", v).apply() }
    private fun size() = when (captionSize) { "short" -> 3 to 18; "lines" -> 14 to 64; else -> 6 to 30 }

    // --- tapping along
    class Tapping(val queue: List<Pair<String, Int>>) { var at by mutableIntStateOf(0); var last: Pair<String, Int>? = null; var whole by mutableStateOf(false) }
    var tapping by mutableStateOf<Tapping?>(null); private set
    fun tapAlong() {
        if (project.cues.isEmpty()) { if (project.lyrics.isBlank()) say("Paste the lyrics first, then tap along to time them.") else spread(); return }
        val first = project.cues.indexOfFirst { it.id in selected }.coerceAtLeast(0)
        tapping = Tapping(project.cues.drop(first).flatMap { c -> c.words.indices.map { c.id to it } })
        begin("Tap to sync"); tab = ""
        player.seek(if (first > 0) max(0.0, project.cues[first].start - 2) else 0.0); player.play()
    }
    fun tap() {
        val g = tapping ?: return; if (g.at >= g.queue.size) return
        var t = max(0.0, player.position - .08 * project.fx.rate)           // people tap slightly after the sound
        val (id, i0) = g.queue[g.at]; var i = i0; val c = project.cue(id) ?: return
        g.last?.let { (was, j) -> val b = project.cue(was)!!
            t = max(t, b.words[j].start + MIN_WORD); b.words[j].end = if (g.whole) t else min(t, b.words[j].start + 1.5)
            if (b !== c) { if (g.whole) { b.end = t; b.retimeEvenly() } else b.end = min(t, b.words.last().end + .25); b.fitWords() } }
        if (g.whole) { val long = max(c.end - c.start, MIN_WORD * c.words.size); c.start = t; c.end = t + long; c.retimeEvenly(); i = c.words.size - 1; g.at += c.words.size }
        else { c.words[i].start = t; c.words[i].end = t + .3; if (i == 0) c.start = t; c.end = t + .3; g.at++ }
        g.last = id to i; changed(false)
        if (g.at >= g.queue.size) tapDone()
    }
    fun tapDone() {
        val g = tapping ?: return; tapping = null; player.pause()
        g.last?.let { (id, i) -> val c = project.cue(id)!!
            if (!g.whole) { c.words[i].end = max(c.words[i].end, c.words[i].start + .6); val rest = c.words.drop(i + 1); c.end = c.words[i].end + .35 * rest.size
                rest.forEachIndexed { k, w -> w.start = c.words[i].end + .35 * k; w.end = w.start + .35 }; c.fitWords() }
            val after = project.cues.dropWhile { it !== c }.drop(1); if (after.isNotEmpty() && after[0].start < c.end) { val by = c.end - after[0].start; after.forEach { it.shift(by) } } }
        finish()
    }

    // --- clips
    fun notHere() = say("Move the playhead inside a clip first.")
    fun cut() { val t = player.position; val id = clip.takeIf { c -> project.piece(c)?.let { it.track != "video" && it.offset < t && t < it.stop } == true } ?: ""
        var made = emptyList<Piece>(); edit("Cut") { made = Edit.cut(it, t, id) }
        if (made.isEmpty()) notHere() else choose((made.firstOrNull { it.track == "video" } ?: made[0]).id) }

    private fun last(ids: Set<String>): Boolean { val main = project.shots.ifEmpty { project.sounds.filter { !it.extra } }; return main.isNotEmpty() && main.all { it.id in ids } }
    fun delete() {
        if (selected.isNotEmpty()) { val ids = selected; edit("Delete caption") { p -> p.cues.removeAll { it.id in ids } }; return }
        val x = project.piece(clip) ?: run { say("Tap a caption or a clip first."); return }
        if (last(Edit.group(project, x.id).map { it.id }.toSet())) { say("This is all that is left of the video. Cut it first, then delete a part."); return }
        edit("Delete clip") { Edit.delete(it, x.id) }
    }
    fun trim(side: String) { val id = clip.ifEmpty { project.shotAt(player.position)?.id ?: "" }; var ok = false; edit("Trim clip") { ok = Edit.trimTo(it, id, player.position, side) }; if (!ok) notHere() }
    fun duplicate() { if (project.piece(clip) == null) { say("Tap a clip first."); return }; var id = ""; edit("Duplicate clip") { id = Edit.duplicate(it, clip) }; choose(id) }
    fun closeGaps() { var n = 0; edit("Close gaps") { n = Edit.closeGaps(it) }; say(if (n > 0) "Closed $n gap${if (n > 1) "s" else ""}." else "There are no gaps between the clips.") }
    fun linked(on: Boolean) = edit(if (on) "Link clips" else "Unlink clips") { it.linked = on }
    fun speed(id: String, v: Double) = edit("Change clip speed", "speed$id") { Edit.setSpeed(it, id, v.coerceIn(.25, 4.0)) }
    fun fade(id: String, into: Boolean, v: Double) = edit(if (into) "Fade in" else "Fade out", "fade$into$id") { p -> Edit.group(p, id, true).forEach { if (into) it.fadeIn = min(v, it.long) else it.fadeOut = min(v, it.long) } }

    fun mark(start: Boolean) { val t = player.position; marks = if (start) t to marks.second?.takeIf { it > t + .1 } else marks.first?.takeIf { it < t - .1 } to t }
    val marked: Pair<Double, Double>? get() { val (a, b) = marks; if (a == null && b == null) return null; val x = max(0.0, a ?: 0.0); val y = min(length, b ?: length); return if (y - x > .1) x to y else null }
    fun cutMarked(keep: Boolean) {
        val (a, b) = marked ?: run { say("Mark where the part starts and ends first."); return }
        val main = project.shots.ifEmpty { project.sounds }
        if (!keep && last(main.filter { it.offset >= a - .01 && it.stop <= b + .01 }.map { it.id }.toSet()) || keep && main.none { it.offset < b && it.stop > a }) { say("Nothing would be left of the video."); return }
        val core = Edit.coreTracks(project)
        edit(if (keep) "Keep marked part" else "Cut out marked part") { if (keep) Edit.keepOnly(it, a, b) else Edit.remove(it, a, b, core) }
        marks = null to null
    }

    fun moveTrack(track: String, at0: Double) = edit(if (track == "video") "Move video" else "Move sound", "track$track") { p ->
        val lane = p.tracks()[track] ?: return@edit; val first = lane.minBy { it.offset }; val at = at0.coerceIn(-max(0.0, first.long - .5), 600.0); val ids = lane.map { it.id }.toSet()
        Edit.shift(p, ids, if (follow) Edit.carried(p, ids) else emptySet(), at - first.offset) }
    /** Keeps a clip off its neighbours and where some of it can still be seen or heard. */
    fun moveClip(p: Project, id: String, to: Double) {
        val one = p.piece(id) ?: return; val group = Edit.group(p, id); var lo = -1e9; var hi = 600 + p.length(info)
        for (x in group) { val by = x.offset - one.offset; val others = p.tracks()[x.track]!!.filter { it !== x }
            lo = max(max(lo, -max(0.0, x.long - .5) - by), others.filter { it.stop <= x.offset + 1e-3 }.maxOfOrNull { it.stop - by } ?: -1e9)
            hi = min(hi, others.filter { it.offset >= x.stop - 1e-3 }.minOfOrNull { it.offset - x.long - by } ?: 1e9) }
        val ids = group.map { it.id }.toSet(); val at = to.coerceIn(lo, max(lo, hi))
        Edit.shift(p, ids, if (follow) Edit.carried(p, ids) else emptySet(), at - one.offset)
    }
    fun sound(track: String, label: String, key: String, change: (Sound) -> Unit) = edit(label, "$key$track") { p -> p.sounds.filter { it.track == track }.forEach(change) }
    fun removeSound(track: String) = edit("Remove sound") { p -> p.sounds.removeAll { it.track == track } }

    fun addVideo(uri: Uri, here: Boolean) { val f = folder ?: return; val t = player.position
        run("Adding it", { w -> store.bring(uri, f, step(w, "Copying it into the project")).let { it to Probe.info(it.path) } }) { (file, i) ->
            if (!i.hasVideo) { say("There is no picture in that file. Use Add a sound instead."); file.delete(); return@run }
            val shot = Shot(path = file.path, end = i.duration)
            if (project.shots.isEmpty()) edit("Add picture") { p ->           // a song gets its first picture
                shot.end = if (i.image) length else min(i.duration, length); p.pieces.forEach { if (it.path.isEmpty()) it.path = p.video }; p.video = file.path; shot.path = ""; p.shots += shot; info = i }
            else edit("Add video") { p -> Edit.insert(p, listOfNotNull(shot, if (i.hasAudio) Sound(path = file.path, end = i.duration, lane = "original") else null), if (here) t else null) }
            choose(shot.id)
        } }

    fun addSound(uri: Uri, backing: Boolean = false, then: (String) -> Unit = {}) { val f = folder ?: return
        run("Adding the sound", { w -> val name = store.nameOf(uri).substringBeforeLast('.'); val file = store.bring(uri, f, step(w, "Copying it into the project", 0.0, .5)); val i = Probe.info(file.path)
            if (!i.hasAudio) { file.delete(); throw MediaProblem("There is no sound in that file.") }; decoder.get(file.path, step(w, "Reading the sound", .5, 1.0)); Triple(file, i, name) }) { (file, i, name) ->
            val s = Sound(path = file.path, end = i.duration, name = name, backing = backing, offset = if (backing) 0.0 else max(0.0, player.position)); edit(if (backing) "Add karaoke track" else "Add sound") { it.sounds += s }; choose(s.id); then(s.track) } }

    fun matchSound(track: String) {
        run("Lining it up", { w -> w.note = "Comparing the two sounds"
            val a = project.sounds.first { !it.extra }; val b = project.sounds.first { it.track == track }
            val x = decoder.get(project.fileOf(a))!!.mono(16_000); val y = decoder.get(project.fileOf(b))!!.mono(16_000)
            val (by, sure) = app.varikal.audio.Measure.offset(x, y); (a.offset - a.begin + by + b.begin) to sure }) { (at, sure) ->
            if (sure < .3) say("They do not sound like the same song, so nothing was moved.") else { moveTrack(track, at); say("Lined up with the original sound.") } }
    }

    // --- sound
    val fxOf: AudioFx get() { rev; return if (fxTrack.isEmpty()) project.fx else project.trackFx[fxTrack] ?: AudioFx() }
    fun fx(values: Map<String, Any>, label: String = "Change sound", track: String = fxTrack) = edit(label, "fx$track${values.keys.sorted()}") { p ->
        if (track.isEmpty()) p.fx = p.fx.with(values) else p.trackFx = p.trackFx + (track to (p.trackFx[track] ?: AudioFx()).with(values).copy(tempo = 1.0)) }
    fun fxLook(name: String, track: String = fxTrack) = fx(JSON.encodeToJsonElement(AudioFx.serializer(), AudioFx()).jsonObject + SOUNDS.getValue(name), "Apply $name", track)

    /** The singer's files for every file in the sung lane, made now where they are missing. */
    private fun split(p: Project, w: Work, to: Double): Map<String, String> {
        val f = folder ?: throw MediaProblem("Open a project first.")
        val memory = android.app.ActivityManager.MemoryInfo().also { context.getSystemService(android.app.ActivityManager::class.java).getMemoryInfo(it) }
        if (memory.totalMem < 3_400_000_000) throw MediaProblem("Taking singer and music apart needs a phone with at least 4 GB of memory. The rest of Varikal works without it.")
        val lane = p.sounds.filter { it.track == p.sungTrack }.map { p.fileOf(it) }.distinct()
        val out = HashMap<String, String>()
        lane.forEachIndexed { k, path ->
            val (singer, _) = halves(f, path); out[path] = singer.path
            if (!singer.exists()) {
                val src = decoder.get(path, step(w, "Reading the sound")) ?: throw MediaProblem("There is no sound to separate.")
                w.note = "Opening the separating file"
                Separate.Demucs(models.file(Model.SEPARATE)).use { Separate.run(src, it, singer, halves(f, path).second, { Thread.interrupted() }, step(w, "Separating singer and music. This takes a while", to * k / lane.size, to * (k + 1) / lane.size)) }
            }
        }
        return out
    }
    private fun halves(f: File, path: String) = File(path).name.let { File(f, "$it.singer.s16") to File(f, "$it.music.s16") }

    fun separate(then: () -> Unit = {}) {
        if (!hasSound) { say("There is no sound to separate."); return }
        need(Model.SEPARATE) { run("Separating singer and music", { w -> split(copy(), w, 1.0); true }) { parted(); say("The song is now two sounds: the music and the singer."); then() } }
    }
    private fun parted() = edit("Separate singer and music") { p ->
        val track = p.sungTrack; val of = p.sounds.filter { it.track == track }.associate { it.id to halves(folder!!, p.fileOf(it)) }
        for ((name, backing) in listOf("Music" to true, "Singer" to false)) { val lane = newId()
            p.sounds += p.sounds.filter { it.id in of }.map { val h = of.getValue(it.id); it.copy(id = newId(), lane = lane, path = (if (backing) h.second else h.first).path, name = name, gain = 0.0, muted = false, backing = backing) } }
        p.sounds.filter { it.id in of }.forEach { it.muted = true } }

    /** Puts a recording from the microphone into the project. */
    fun addVoice(file: File, offset: Double, long: Double, muteOld: Boolean, polish: Boolean, muteTakes: Boolean): String {
        val n = 1 + (project.sounds.mapNotNull { Regex("Voice (\\d+)").matchEntire(it.name)?.groupValues?.get(1)?.toInt() }.maxOrNull() ?: 0)
        val s = Sound(path = file.path, begin = max(0.0, -offset), end = long, offset = max(0.0, offset), name = "Voice $n")
        edit("Record voice") { p ->
            if (muteTakes) p.sounds.filter { it.name.startsWith("Voice ") }.forEach { it.muted = true }
            if (muteOld) p.sounds.filter { !it.extra || it.name == "Singer" }.forEach { it.muted = true }
            p.sounds += s
            if (polish) p.trackFx = p.trackFx + (s.track to AudioFx().with(SOUNDS.getValue("Karaoke stage")))
        }
        return s.id
    }
    /** Shows what was filmed between [start] and [stop]. */
    fun addCamera(file: File, offset: Double, start: Double, stop: Double) {
        val i = Probe.info(file.path); val begin = (start - offset).coerceIn(0.0, max(0.0, i.duration - .2)); val end = min(i.duration, max(begin + .2, stop - offset))
        val shot = Shot(path = file.path, offset = offset + begin, begin = begin, end = end)
        edit("Add camera video") { p ->
            if (p.shots.isEmpty()) { p.pieces.forEach { if (it.path.isEmpty()) it.path = p.video }; p.video = file.path; shot.path = ""; p.shots += shot; info = i }
            else if (Edit.layOver(p, shot)) info = i }
        choose(shot.id)
    }

    // --- picture
    fun grade(values: Map<String, Any?>, label: String = "Adjust picture") = edit(label, "grade${values.keys.sorted()}") { it.grade = it.grade.with(values) }
    fun gradeLook(name: String) = edit("Apply $name") { it.grade = Grade().with(GRADES.getValue(name)) }
    fun frame(f: Frame) = edit("Change video shape", "frame") { it.frame = f }
    val placed: List<Shot> get() { rev; return project.shots.filter { it.id == clip }.ifEmpty { project.shots } }
    fun placePicture(label: String = "Place picture", key: String = "", change: (Shot) -> Unit) { val ids = placed.map { it.id }.toSet(); edit(label, key) { p -> p.shots.filter { it.id in ids }.forEach(change) } }

    // --- files
    fun readLyrics(uri: Uri) = try {
        val name = store.nameOf(uri); val text = context.contentResolver.openInputStream(uri)!!.use { String(it.readNBytesUpTo(2_000_000)) }.removePrefix("\uFEFF")
        if (LyricFile.isTimed(name, text)) { val cues = LyricFile.load(name, text); if (cues.isEmpty()) say("There are no lyrics in that file.") else { put(cues, "Open lyrics"); say("${cues.size} captions opened.") } }
        else { lyrics(text); say("The words are in the box. Now time them.") }
    } catch (e: Exception) { trouble = "That file could not be read as lyrics." }

    fun writeLyrics(kind: String): File {
        val f = File(context.cacheDir, "share").apply { mkdirs() }; val out = File(f, "${name.replace('/', ' ')}.$kind")
        out.writeText(when (kind) { "srt" -> LyricFile.dumpSrt(project.cues); "lrc" -> LyricFile.dumpLrc(project.cues); else -> LyricFile.dump(project.cues, project.language) }); return out
    }

    fun addFont(uri: Uri) {
        val to = File(fontFolder, store.nameOf(uri).replace('/', ' '))
        try { context.contentResolver.openInputStream(uri)!!.use { i -> to.outputStream().use { i.copyTo(it) } }; android.graphics.Typeface.Builder(to).build() ?: throw java.io.IOException(); fonts = Fonts(context.assets, fontFolder); view.painter(painter); style(mapOf("font" to to.nameWithoutExtension)); say("Font added.") }
        catch (_: Exception) { to.delete(); trouble = "That is not a font this phone can use. Choose a .ttf or .otf file." }
    }

    fun save(p: Project, o: SaveOptions, done: (File) -> Unit) {
        flush(); player.pause()
        val out = store.free(File(context.cacheDir, "share").apply { mkdirs() }, name, "mp4")
        run("Saving the video", { w -> Export.save(p, o, out, kitchen, CaptionPainter(Fonts(context.assets, fontFolder))) { f, note -> w.share = f; w.note = "$note. Keep Varikal open" }; out }, done)
    }

    // --- practice
    fun practice(language: String, captions: Boolean = true) = try { rehearse(language, captions) } catch (e: Exception) { trouble = plain(e) }
    private fun rehearse(language: String, captions: Boolean) {
        val f = File(store.root, "example-$language"); f.deleteRecursively(); f.mkdirs(); store.rename(f, "Practice: ${LANGUAGES[language]}")
        for ((a, b) in listOf("$language.mp4" to "Practice song.mp4", "music.m4a" to "Practice music.m4a")) context.assets.open("example/$a").use { i -> File(f, b).outputStream().use { i.copyTo(it) } }
        val p = fresh(File(f, "Practice song.mp4"), language); if (captions) p.cues = practiceCues(language).toMutableList()
        store.save(f, p.toJson()); show(f, p)
    }
    val practising get() = folder?.name?.startsWith("example-") == true
    fun practiceCues(language: String): List<Cue> = (JSON.parseToJsonElement(context.assets.open("example/songs.json").reader().use { it.readText() }).jsonObject.getValue(language) as JsonArray).map { l ->
        Cue.of((l as JsonArray).map { w -> w as JsonArray; Word((w[0] as JsonPrimitive).content, (w[2] as JsonPrimitive).content.toDouble(), (w[3] as JsonPrimitive).content.toDouble(), (w[1] as JsonPrimitive).content) }) }
    fun practiceWords() = put(practiceCues(project.language), "Time lyrics")
    /** The practice song's parts were made apart, so this needs no waiting. */
    fun practiceParts(singer: Boolean) { val f = File(folder!!, "Practice music.m4a")
        edit("Separate singer and music") { p -> if (p.sounds.none { it.backing }) Edit.mirrorTrack(p, "original", f.path, "Music"); p.sounds.forEach { it.muted = if (it.backing) singer else !it.extra && !singer } } }

    fun playFrom(t: Double) { player.pause(); player.seek(t); viewModelScope.launch { delay(350); while (!ready) delay(50); player.play() } }
}

private fun java.io.InputStream.readNBytesUpTo(n: Int): ByteArray { val o = java.io.ByteArrayOutputStream(); val b = ByteArray(1 shl 14); while (o.size() < n) { val k = read(b); if (k < 0) break; o.write(b, 0, k) }; return o.toByteArray() }
