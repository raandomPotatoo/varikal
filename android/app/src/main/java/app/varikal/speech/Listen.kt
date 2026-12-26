package app.varikal.speech

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import app.varikal.core.Cue
import app.varikal.core.Romanizer
import app.varikal.core.Segment
import app.varikal.core.Word
import java.io.Closeable
import java.io.File
import java.nio.FloatBuffer
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/** Turns singing into the likelihood of every letter of one language, 50 times a second. */
class Listener(model: File, letters: List<String>, private val lang: String, threads: Int = max(2, min(4, Runtime.getRuntime().availableProcessors() / 2))) : Closeable {
    private val env = OrtEnvironment.getEnvironment()
    // The special kernels for the newest ARM processors gave wrong letters when tried with this file, so they stay off.
    private val session = env.createSession(model.path, OrtSession.SessionOptions().apply { addConfigEntry("mlas.disable_kleidiai", "1"); setIntraOpNumThreads(threads); setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT) })
    private val all = letters.size
    private val keep = keep(letters, lang)
    val names = keep.map { letters[it] }
    private val more: IntArray = IntArray(all) { -1 }      // letters of a sister script, added to the ones they stand for

    init { if (lang == "hi") { val at = names.withIndex().associate { it.value to it.index }; letters.forEachIndexed { i, l -> URDU[l]?.let { d -> more[i] = at[d] ?: -1 } } } }

    /** Logarithms of how likely each of [names] is. Long sound is taken in overlapping parts. */
    fun hear(voice: FloatArray, stop: () -> Boolean = { false }, step: (Double) -> Unit = {}): Array<FloatArray> {
        val total = max(1, voice.size / HOP)
        val out = Array(total) { FloatArray(names.size) { -12f }.also { it[0] = 0f } }
        var a = 0; step(0.0)
        while (a < voice.size) {
            if (stop()) throw InterruptedException()
            val lo = max(0, a - MARGIN); val hi = min(voice.size, a + CHUNK + MARGIN)
            val part = voice.copyOfRange(lo, max(hi, lo + Align.RATE / 2))
            val got = run(part)
            val first = a / HOP; val last = min(total, (a + CHUNK) / HOP); val from = first - lo / HOP
            for (t in 0 until last - first) if (from + t < got.size) out[first + t] = got[from + t]
            a += CHUNK; step(min(1.0, hi.toDouble() / voice.size))
        }
        return out
    }

    private fun run(x: FloatArray): Array<FloatArray> {
        var mean = 0.0; for (v in x) mean += v; mean /= x.size
        var dev = 0.0; for (v in x) dev += (v - mean) * (v - mean); dev = sqrt(dev / x.size) + 1e-7
        val y = FloatArray(x.size) { ((x[it] - mean) / dev).toFloat() }
        OnnxTensor.createTensor(env, FloatBuffer.wrap(y), longArrayOf(1, y.size.toLong())).use { t -> session.run(mapOf("x" to t)).use { r ->
            val o = r[0] as OnnxTensor; val b = o.floatBuffer; val frames = o.info.shape[1].toInt(); val row = FloatArray(all)
            return Array(frames) { f -> b.position(f * all); b.get(row); pick(row) }
        } }
    }

    private fun pick(row: FloatArray): FloatArray {
        var top = -1e30f; for (v in row) top = max(top, v)
        val q = DoubleArray(names.size) { exp((row[keep[it]] - top).toDouble()) }
        for (i in more.indices) if (more[i] >= 0) q[more[i]] += exp((row[i] - top).toDouble())
        val sum = q.sum() + 1e-30
        return FloatArray(q.size) { ln(q[it] / sum + 1e-9).toFloat() }
    }

    override fun close() { session.close() }

    companion object {
        private const val HOP = 320
        private const val CHUNK = 20 * Align.RATE
        private const val MARGIN = 2 * Align.RATE
        // The model writes some Hindi speech in Urdu letters. The sounds are the same.
        private val URDU = "ब ب|प پ|त ت|ट ٹ|स ث|ज ج|च چ|ह ح|ख خ|द د|ड ڈ|ज ذ|र ر|ड ڑ|ज ز|ज ژ|स س|श ش|स ص|ज ض|त ط|ज ظ|अ ع|ग غ|फ ف|क ق|क ک|ग گ|ल ل|म م|न ن|ं ں|व و|ह ہ|ह ھ|ी ی|े ے|ा ا|आ آ|ई ئ|अ ء"
            .split("|").associate { it.split(" ").let { (d, u) -> u to d } }

        /** The model's letters in order. The file has a letter and its number on each line. */
        fun letters(text: String): List<String> = text.lines().filter { it.isNotEmpty() }.map { if (it.startsWith("  ")) " " else it.substringBeforeLast(' ') }

        fun keep(letters: List<String>, lang: String): List<Int> = letters.indices.filter { i -> i == 0 || letters[i] == " " || (letters[i].length == 1 && letters[i][0].code in Romanizer.block(lang)) }

        /** What was heard, as words in their own script with their times. */
        fun words(heard: Array<FloatArray>, names: List<String>): List<Word> {
            val out = mutableListOf<Word>(); val now = StringBuilder(); var a = 0; var b = 0; var sure = 0.0; var n = 0; var last = 0
            fun end() { if (now.isNotEmpty()) out += Word(now.toString(), a * Align.FRAME, (b + 1) * Align.FRAME, now.toString(), sure / max(1, n)); now.clear(); sure = 0.0; n = 0 }
            heard.forEachIndexed { t, row ->
                var k = 0; for (i in row.indices) if (row[i] > row[k]) k = i
                if (k != 0 && k != last) { if (names[k] == " ") end() else { if (now.isEmpty()) a = t; now.append(names[k]); b = t; sure += exp(row[k].toDouble()); n++ } }
                else if (k != 0 && names[k] != " ") b = t
                last = k
            }
            end()
            // A sign that only belongs after a letter cannot be a word, and hums come out as lone unsure letters.
            return out.filter { w -> w.text.any { it.isLetter() } && !(w.text.length == 1 && w.conf < .6) }
        }

        /** Captions from what was heard, in English letters. */
        fun captions(heard: Array<FloatArray>, names: List<String>, voice: FloatArray, isolated: Boolean, maxWords: Int = 6, maxChars: Int = 30): List<Cue> {
            val words = words(heard, names).map { it.copy(text = Romanizer.word(it.text), conf = Math.rint(it.conf * 1000) / 1000) }.filter { it.text.isNotEmpty() }
            Align.holdNotes(words, voice, if (isolated) 4.0 else Align.MIX_HOLD)
            return Segment.build(words, maxWords, maxChars)
        }
    }
}
