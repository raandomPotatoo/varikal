package app.varikal.core

import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.JsonTransformingSerializer
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject
import java.util.UUID
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/*
 * The project: words, captions, look, sound and picture. The names in the file are those of the PC
 * program, so a project can be opened by either. All times are seconds on the project's own clock.
 */

val LANGUAGES = linkedMapOf("ml" to "Malayalam", "ta" to "Tamil", "hi" to "Hindi")
const val MIN_WORD = 0.04

val JSON = Json { ignoreUnknownKeys = true; encodeDefaults = true; coerceInputValues = true }

fun newId(): String = UUID.randomUUID().toString().replace("-", "").take(8)

/** The PC program writes whole numbers as 5.0 in some places; either is fine for a count. */
object LooseInt : JsonTransformingSerializer<Int>(Int.serializer()) {
    override fun transformDeserialize(element: JsonElement): JsonElement =
        (element as? JsonPrimitive)?.content?.toDoubleOrNull()?.let { JsonPrimitive(it.toInt()) } ?: element
}

@Serializable
data class Word(
    var text: String, var start: Double, var end: Double,
    var native: String = "",        // the word in its own script, when known
    var conf: Double = 1.0,         // how sure the listening was, 0..1
    var br: Boolean = false,        // start a new line after this word
)

/** One caption on screen, holding the words sung while it shows. */
@Serializable
data class Cue(
    var words: MutableList<Word>, var start: Double, var end: Double,
    var id: String = newId(),
    var style: JsonObject = JsonObject(emptyMap()),     // what differs from the project's style
    var edited: Boolean = false,
) {
    val text: String
        get() = buildString { words.forEachIndexed { i, w -> append(w.text); if (i < words.size - 1) append(if (w.br) "\n" else " ") } }

    fun deep(id: String = this.id) = copy(words = words.map { it.copy() }.toMutableList(), id = id)

    fun shift(dt: Double) {
        start += dt; end += dt
        for (w in words) { w.start += dt; w.end += dt }
    }

    /** Move an edge. Words that would fall outside are squeezed inside. */
    fun trim(start: Double? = null, end: Double? = null) {
        val need = MIN_WORD * max(1, words.size)
        if (start != null) this.start = max(0.0, min(start, this.end - need))
        if (end != null) this.end = max(end, this.start + need)
        fitWords()
    }

    /** Keep words ordered, apart and inside the caption. */
    fun fitWords() {
        var lo = start
        words.forEachIndexed { i, w ->
            val hi = end - MIN_WORD * (words.size - 1 - i)
            w.start = min(max(w.start, lo), hi - MIN_WORD)
            w.end = min(max(w.end, w.start + MIN_WORD), hi)
            lo = w.end
        }
    }

    /** Spread the words over the caption, longer words taking longer. */
    fun retimeEvenly() {
        val weights = words.map { max(1, it.text.length) + 1 }
        val total = weights.sum()
        val span = end - start
        var t = start
        words.zip(weights) { w, k -> w.start = t; t += span * k / total; w.end = t }
    }

    /** Replace the text while keeping the timing of words that survive. */
    fun setText(text: String) {
        val new = text.trim().lines().flatMap { line ->
            val t = line.split(Regex("\\s+")).filter { it.isNotEmpty() }
            t.mapIndexed { i, x -> x to (i == t.size - 1) }
        }.toMutableList()
        if (new.isEmpty()) return
        new[new.size - 1] = new.last().first to false
        val old = words
        val out = mutableListOf<Word>()
        for ((op, i1, i2, j1, j2) in Diff.ops(old.map { it.text.lowercase() }, new.map { it.first.lowercase() })) {
            if (op == "delete") continue
            if (op == "equal" || (op == "replace" && i2 - i1 == j2 - j1)) {
                for (k in 0 until i2 - i1) out += old[i1 + k].copy(text = new[j1 + k].first, br = new[j1 + k].second, conf = 1.0)
                continue
            }
            // Different word counts: share the replaced span out by length.
            var t0: Double
            var t1: Double
            if (op == "replace") { t0 = old[i1].start; t1 = old[i2 - 1].end } else {
                t0 = if (i1 > 0) old[i1 - 1].end else start
                t1 = if (i1 < old.size) old[i1].start else end
            }
            if (t1 - t0 < MIN_WORD * (j2 - j1)) {
                if (out.isNotEmpty()) {         // no room was left for new words: borrow from the word before
                    t1 = max(t1, out.last().end)
                    t0 = (out.last().start + out.last().end) / 2
                    out.last().end = t0
                } else t1 = t0 + MIN_WORD * (j2 - j1)
            }
            val part = Cue((j1 until j2).map { Word(new[it].first, 0.0, 0.0, br = new[it].second) }.toMutableList(), t0, t1)
            part.retimeEvenly()
            out += part.words
        }
        words = out
        fitWords()
    }

    companion object {
        fun of(words: List<Word>) = Cue(words.toMutableList(), words.first().start, words.last().end)
    }
}

@Serializable
data class Style(
    val font: String = "Poppins", @Serializable(LooseInt::class) val weight: Int = 800, val italic: Boolean = false,
    val size: Double = 7.0,                                                 // percent of the shorter side
    val case: String = "none",                                              // none | upper | lower | title
    @SerialName("letter_spacing") val letterSpacing: Double = 0.0,
    @SerialName("line_height") val lineHeight: Double = 1.15,
    val align: String = "center",
    val x: Double = 0.5, val y: Double = 0.58, val width: Double = 0.84,    // the middle of the text, as shares of the frame
    val color: String = "#FFFFFF",
    @SerialName("active_color") val activeColor: String = "#FFC83D",
    @SerialName("sung_color") val sungColor: String = "#FFC83D",
    val outline: Double = 5.0, @SerialName("outline_color") val outlineColor: String = "#E6101014",
    val shadow: Double = 6.0, @SerialName("shadow_blur") val shadowBlur: Double = 12.0,
    @SerialName("shadow_color") val shadowColor: String = "#99000000",
    val box: Boolean = false, @SerialName("box_color") val boxColor: String = "#B3101014",
    @SerialName("box_pad") val boxPad: Double = 35.0, @SerialName("box_radius") val boxRadius: Double = 30.0,
    val karaoke: String = "fill",                                           // none | word | fill | box | pop | reveal
    @SerialName("word_box_color") val wordBoxColor: String = "#FFE5484D",
    val enter: String = "fade", val leave: String = "fade", val anim: Double = 0.15,
    val lines: String = "one",                                              // one caption, or a "scroll" of several
    @Serializable(LooseInt::class) val around: Int = 1, val dim: Double = 45.0,
) {
    fun merged(over: Map<String, JsonElement>): Style {
        if (over.isEmpty()) return this
        val all = JSON.encodeToJsonElement(serializer(), this).jsonObject
        return JSON.decodeFromJsonElement(serializer(), JsonObject(all + over.filterKeys { it in all && over[it] !is JsonNull }))
    }
}

@Serializable
data class AudioFx(
    val enabled: Boolean = true,
    val pitch: Double = 0.0, val tempo: Double = 1.0, val gain: Double = 0.0, val highpass: Double = 20.0,
    val bass: Double = 0.0, val presence: Double = 0.0, val treble: Double = 0.0,
    @SerialName("comp_on") val compOn: Boolean = false, @SerialName("comp_threshold") val compThreshold: Double = -18.0,
    @SerialName("comp_ratio") val compRatio: Double = 3.0, @SerialName("comp_attack") val compAttack: Double = 8.0,
    @SerialName("comp_release") val compRelease: Double = 120.0, @SerialName("comp_makeup") val compMakeup: Double = 0.0,
    val reverb: Double = 0.0, @SerialName("reverb_size") val reverbSize: Double = 0.5, @SerialName("reverb_damping") val reverbDamping: Double = 0.5,
    val echo: Double = 0.0, @SerialName("echo_time") val echoTime: Double = 0.3, @SerialName("echo_feedback") val echoFeedback: Double = 0.3,
    val limiter: Boolean = true,
    val denoise: Double = 0.0, val rumble: Double = 0.0, @Serializable(LooseInt::class) val hum: Int = 0, val pops: Double = 0.0,
    val deess: Double = 0.0, val gate: Double = 0.0,
    val character: Double = 0.0, val warmth: Double = 0.0, val air: Double = 0.0, val drive: Double = 0.0, val double: Double = 0.0,
) {
    val rate get() = if (enabled) tempo else 1.0
    val neutral
        get() = !enabled || (pitch == 0.0 && abs(tempo - 1) <= 1e-6 && gain == 0.0 && highpass <= 20 && bass == 0.0 && presence == 0.0 &&
            treble == 0.0 && !compOn && reverb == 0.0 && echo == 0.0 && denoise == 0.0 && pops == 0.0 && rumble == 0.0 && hum == 0 &&
            deess == 0.0 && gate == 0.0 && character == 0.0 && warmth == 0.0 && air == 0.0 && drive == 0.0 && double == 0.0)
}

/** A stretch of a file, placed on the project's clock. Cutting only changes these numbers, never the file. */
@Serializable
sealed class Piece {
    abstract var path: String       // empty means the project's own video
    abstract var offset: Double
    abstract var begin: Double
    abstract var end: Double        // 0 means up to the end of the file, until it is known
    abstract var fadeIn: Double
    abstract var fadeOut: Double
    abstract var speed: Double
    abstract var link: String
    abstract var id: String
    abstract val track: String
    abstract fun dup(): Piece

    val long get() = max(0.0, end - begin) / speed
    val stop get() = offset + long
    fun source(t: Double) = begin + (t - offset) * speed

    /** How far a fade has come at [t]: 0 is gone, 1 is fully there. */
    fun level(t: Double): Double {
        val up = if (fadeIn > 0) (t - offset) / fadeIn else 1.0
        val down = if (fadeOut > 0) (stop - t) / fadeOut else 1.0
        return min(1.0, min(up, down)).coerceAtLeast(0.0)
    }
}

@Serializable
data class Shot(
    override var path: String = "", override var offset: Double = 0.0, override var begin: Double = 0.0, override var end: Double = 0.0,
    @SerialName("fade_in") override var fadeIn: Double = 0.0, @SerialName("fade_out") override var fadeOut: Double = 0.0,
    override var speed: Double = 1.0, override var link: String = "", override var id: String = newId(),
    @Serializable(LooseInt::class) var turn: Int = 0, var mirror: Boolean = false, var zoom: Double = 1.0, var x: Double = 0.0, var y: Double = 0.0,
) : Piece() {
    override val track get() = "video"
    override fun dup() = copy()
    fun turned(w: Int, h: Int) = if (turn % 180 != 0) h to w else w to h
}

@Serializable
data class Sound(
    override var path: String = "", override var offset: Double = 0.0, override var begin: Double = 0.0, override var end: Double = 0.0,
    @SerialName("fade_in") override var fadeIn: Double = 0.0, @SerialName("fade_out") override var fadeOut: Double = 0.0,
    override var speed: Double = 1.0, override var link: String = "", override var id: String = newId(),
    var gain: Double = 0.0, var muted: Boolean = false, var name: String = "Original",
    var backing: Boolean = false,           // music to sing to; lyrics are never listened for in it
    var lane: String = "",                  // pieces cut from one sound stay in its lane
) : Piece() {
    override val track get() = lane.ifEmpty { id }
    override fun dup() = copy()
    val extra get() = track != "original"
}

private fun straight(): Map<String, List<List<Double>>> = listOf("rgb", "r", "g", "b").associateWith { listOf(listOf(0.0, 0.0), listOf(1.0, 1.0)) }

@Serializable
data class Grade(
    val enabled: Boolean = true,
    val brightness: Double = 0.0, val contrast: Double = 0.0, val highlights: Double = 0.0, val shadows: Double = 0.0,
    val saturation: Double = 0.0, val warmth: Double = 0.0, val tint: Double = 0.0, val sharpness: Double = 0.0,
    val vignette: Double = 0.0, @SerialName("vignette_size") val vignetteSize: Double = 50.0,
    val curves: Map<String, List<List<Double>>> = straight(),
) {
    fun curve(name: String) = curves[name] ?: listOf(listOf(0.0, 0.0), listOf(1.0, 1.0))
    val neutral
        get() = !enabled || (listOf("rgb", "r", "g", "b").all { curve(it) == listOf(listOf(0.0, 0.0), listOf(1.0, 1.0)) } &&
            listOf(brightness, contrast, highlights, shadows, saturation, warmth, tint, sharpness, vignette).all { it == 0.0 })
}

val SHAPES = linkedMapOf("original" to 0.0, "9:16" to 9 / 16.0, "4:5" to 4 / 5.0, "1:1" to 1.0, "16:9" to 16 / 9.0)

@Serializable
data class Frame(val shape: String = "original", val fill: String = "crop", val pan: Double = 0.5) {
    /** The finished size for a [w] by [h] video. The shorter side is kept. */
    fun size(w: Int, h: Int): Pair<Int, Int> {
        val ratio = SHAPES[shape] ?: 0.0
        if (ratio == 0.0 || w == 0 || h == 0 || abs(w.toDouble() / h - ratio) < 0.004) return w to h
        val short = min(w, h).toDouble()
        val (a, b) = if (ratio < 1) short to short / ratio else short * ratio to short
        return Math.rint(a / 2).toInt() * 2 to Math.rint(b / 2).toInt() * 2
    }
}

/** What a file holds. */
data class Info(val duration: Double, val width: Int = 0, val height: Int = 0, val hasAudio: Boolean = true, val fps: Double = 30.0,
                val rotation: Int = 0, val bitrate: Int = 0, val image: Boolean = false) {
    val hasVideo get() = width > 0
}

@Serializable
class Project(
    var video: String = "", var language: String = "ml", var lyrics: String = "",
    var cues: MutableList<Cue> = mutableListOf(),
    var style: Style = Style(), var fx: AudioFx = AudioFx(),
    @SerialName("track_fx") var trackFx: Map<String, AudioFx> = emptyMap(),
    var grade: Grade = Grade(), var frame: Frame = Frame(),
    var shots: MutableList<Shot> = mutableListOf(Shot(id = "video", link = "first")),
    var sounds: MutableList<Sound> = mutableListOf(Sound(id = "original", link = "first")),
    var linked: Boolean = false, val format: Int = 3,
) {
    fun sort() = cues.sortWith(compareBy({ it.start }, { it.end }))
    fun cue(id: String) = cues.firstOrNull { it.id == id }
    fun cuesAt(t: Double) = cues.filter { it.start <= t && t < it.end }
    val pieces: List<Piece> get() = shots + sounds
    fun piece(id: String): Piece? = pieces.firstOrNull { it.id == id }

    /** Pieces by track: the picture first, then one entry for each sound lane. */
    fun tracks(): LinkedHashMap<String, MutableList<Piece>> {
        val out = LinkedHashMap<String, MutableList<Piece>>()
        if (shots.isNotEmpty()) out["video"] = shots.toMutableList()
        for (s in sounds) out.getOrPut(s.track) { mutableListOf() } += s
        return out
    }

    fun soundLanes(): Map<String, List<Sound>> = sounds.groupBy { it.track }
    fun shotAt(t: Double) = shots.firstOrNull { it.offset - 1e-3 <= t && t < it.stop - 1e-3 }
    fun fileOf(s: Piece) = s.path.ifEmpty { video }
    fun heard() = sounds.filter { !it.muted }

    /** The sound the lyrics belong to: the first one that can be heard. */
    fun sung(): Sound? {
        val voices = sounds.filter { !it.backing }.ifEmpty { sounds }
        return voices.firstOrNull { !it.muted } ?: voices.firstOrNull()
    }

    val sungTrack get() = sung()?.track ?: ""

    /** Size of the finished video. Turning the first clip on its side turns the whole video. */
    fun canvas(info: Info?, frame: Frame = this.frame): Pair<Int, Int> {
        val (w, h) = (info?.width ?: 0) to (info?.height ?: 0)
        val (a, b) = shots.firstOrNull()?.turned(w, h) ?: (w to h)
        return frame.size(a, b)
    }

    fun length(info: Info?): Double = when {
        info == null -> 0.0
        info.hasVideo -> shots.maxOfOrNull { it.stop } ?: 0.0
        else -> sounds.filter { !it.extra }.ifEmpty { sounds }.maxOfOrNull { it.stop } ?: 0.0
    }

    fun toJson(): String = JSON.encodeToString(serializer(), this)

    companion object {
        fun fromJson(text: String): Project = JSON.decodeFromString(serializer(), text)
    }
}

/** What Python's difflib finds, for word lists: the longest run in common first, then either side of it. */
object Diff {
    data class Op(val kind: String, val i1: Int, val i2: Int, val j1: Int, val j2: Int)

    private fun <T> blocks(a: List<T>, b: List<T>): List<IntArray> {
        val at = HashMap<T, MutableList<Int>>()
        b.forEachIndexed { j, x -> at.getOrPut(x) { mutableListOf() } += j }
        val out = mutableListOf<IntArray>()
        fun go(alo: Int, ahi: Int, blo: Int, bhi: Int) {
            var bi = alo; var bj = blo; var size = 0
            var runs = HashMap<Int, Int>()
            for (i in alo until ahi) {
                val next = HashMap<Int, Int>()
                for (j in at[a[i]] ?: emptyList()) {
                    if (j < blo) continue
                    if (j >= bhi) break
                    val k = (runs[j - 1] ?: 0) + 1
                    next[j] = k
                    if (k > size) { bi = i - k + 1; bj = j - k + 1; size = k }
                }
                runs = next
            }
            if (size == 0) return
            go(alo, bi, blo, bj)
            out += intArrayOf(bi, bj, size)
            go(bi + size, ahi, bj + size, bhi)
        }
        go(0, a.size, 0, b.size)
        return out
    }

    fun <T> ops(a: List<T>, b: List<T>): List<Op> {
        val joined = mutableListOf<IntArray>()
        for (m in blocks(a, b)) {
            val p = joined.lastOrNull()
            if (p != null && p[0] + p[2] == m[0] && p[1] + p[2] == m[1]) p[2] += m[2] else joined += m
        }
        joined += intArrayOf(a.size, b.size, 0)
        val out = mutableListOf<Op>()
        var i = 0; var j = 0
        for ((ai, bj, n) in joined) {
            val kind = if (i < ai && j < bj) "replace" else if (i < ai) "delete" else if (j < bj) "insert" else ""
            if (kind.isNotEmpty()) out += Op(kind, i, ai, j, bj)
            if (n > 0) out += Op("equal", ai, ai + n, bj, bj + n)
            i = ai + n; j = bj + n
        }
        return out
    }

    fun ratio(a: String, b: String): Double =
        if (a.isEmpty() && b.isEmpty()) 1.0 else 2.0 * blocks(a.toList(), b.toList()).sumOf { it[2] } / (a.length + b.length)
}
