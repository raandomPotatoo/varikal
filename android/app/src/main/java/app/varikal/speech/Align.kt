package app.varikal.speech

import app.varikal.core.MIN_WORD
import app.varikal.core.Word
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/** Finds when known lyrics are sung, from how likely each sound is in every 20 ms. */
object Align {
    const val FRAME = 0.02
    const val RATE = 16_000
    const val BLANK = 0
    const val STAR = -1             // stands for any sound at all
    const val MIX_HOLD = 0.3        // with music still in, loudness cannot tell when a note ends

    class Span(val a: Int, val b: Int, val conf: Double)

    /**
     * Best frames for each word of each line. A word is a list of sounds, or [STAR] when it cannot be spelled.
     * [free] allows passages that are not in the lyrics between lines; [partial] lets whole lines be left out at either end.
     */
    fun viterbi(logp: Array<FloatArray>, lines: List<List<List<Int>>>, partial: Boolean = false, free: Boolean = true, starCost: Double = -2.9): List<List<Span?>> {
        val frames = logp.size
        val tok = mutableListOf<Int>(); val owner = mutableListOf<Pair<Int, Int>?>()
        val starts = mutableListOf<Int>(); val ends = mutableListOf<Int>()
        fun add(t: Int, who: Pair<Int, Int>? = null): Int { tok += t; owner += who; return tok.size - 1 }
        val none = lines.map { l -> l.map { null } }

        starts += add(BLANK)
        lines.forEachIndexed { li, line ->
            if (free) { add(STAR); starts += add(BLANK) }
            line.forEachIndexed { wi, word -> for (t in word) { add(t, li to wi); add(BLANK) } }
            ends += tok.size - 1
        }
        if (free) { add(STAR); ends += add(BLANK) }
        val n = tok.size
        if (frames == 0 || n < 2) return none

        val star = DoubleArray(frames) { t -> val r = logp[t]; var m = -1e30; for (k in 1 until r.size) m = max(m, r[k].toDouble()); max(r[BLANK].toDouble(), m + starCost) }
        val skip = BooleanArray(n) { s ->       // may this state be entered from two back?
            if (s < 2) false
            else if (tok[s] == BLANK) tok[s - 1] == STAR && owner[s - 1] == null
            else tok[s - 1] == BLANK && tok[s] != tok[s - 2] && !(tok[s] == STAR && owner[s] == null)
        }
        val toks = tok.toIntArray()
        fun emit(t: Int, s: Int) = if (toks[s] == STAR) star[t] else logp[t][toks[s]].toDouble()

        val neg = -1e30
        var score = DoubleArray(n) { neg }
        for (s in if (partial) starts else starts.take(2)) { score[s] = 0.0; if (s + 1 < n) score[s + 1] = 0.0 }
        for (s in 0 until n) score[s] += emit(0, s)
        // Two bits for each step keep a long song's search small.
        val width = (n + 3) / 4
        val back = Array(frames) { if (it == 0) ByteArray(0) else ByteArray(width) }
        var next = DoubleArray(n)
        for (t in 1 until frames) {
            val row = back[t]
            for (s in 0 until n) {
                var best = score[s]; var how = 0
                if (s >= 1 && score[s - 1] > best) { best = score[s - 1]; how = 1 }
                if (skip[s] && score[s - 2] > best) { best = score[s - 2]; how = 2 }
                next[s] = best + emit(t, s)
                if (how != 0) row[s shr 2] = (row[s shr 2].toInt() or (how shl ((s and 3) * 2))).toByte()
            }
            val x = score; score = next; next = x
        }
        val closing = (if (partial) ends else if (free) ends.takeLast(2) else ends.takeLast(1)).flatMap { listOf(it, it - 1) }.toSortedSet()
        var s = closing.maxBy { score[it] }
        if (score[s] <= neg / 2) return none        // more sounds than time
        val spans = HashMap<Pair<Int, Int>, DoubleArray>()
        for (t in frames - 1 downTo 0) {
            owner[s]?.let { who ->
                val sp = spans.getOrPut(who) { doubleArrayOf(t.toDouble(), t.toDouble(), 0.0, 0.0) }
                sp[0] = t.toDouble(); sp[2] += exp(emit(t, s)); sp[3]++
            }
            if (t > 0) s -= (back[t][s shr 2].toInt() shr ((s and 3) * 2)) and 3
        }
        return lines.mapIndexed { li, l -> l.indices.map { wi -> spans[li to wi]?.let { Span(it[0].toInt(), it[1].toInt(), it[2] / it[3]) } } }
    }

    private val REPEAT = Regex("\\s*[(\\[]?\\s*(?:x\\s*(\\d)|(\\d)\\s*x|\\((\\d)\\))\\s*[)\\]]?\\s*$", RegexOption.IGNORE_CASE)
    private val HEADING = Regex("[\\[{(].*[\\]})]\\s*:?")
    private val WORDY = Regex("[\\p{L}\\p{N}\\p{M}_]")

    /** Cleans pasted lyrics: drops headings such as [Chorus] and writes out "(x2)". */
    fun lyricLines(text: String): List<List<String>> {
        val out = mutableListOf<List<String>>()
        for (raw in text.lines()) {
            var line = raw.trim()
            if (line.isEmpty() || (HEADING.matches(line) && !line.startsWith("("))) continue
            var times = 1
            REPEAT.find(line)?.let { m ->
                times = m.groupValues.drop(1).first { it.isNotEmpty() }.toInt().coerceIn(1, 8)
                line = line.substring(0, m.range.first).trim()
            }
            if (line.isEmpty()) { out.lastOrNull()?.let { last -> repeat(times - 1) { out += last } }; continue }
            val words = line.split(Regex("\\s+")).filter { WORDY.containsMatchIn(it) }
            if (words.isNotEmpty()) repeat(times) { out += words }
        }
        return out
    }

    fun loudness(voice: FloatArray): DoubleArray {
        val hop = (FRAME * RATE).toInt()
        return DoubleArray(voice.size / hop) { k -> var sum = 0.0; for (i in k * hop until (k + 1) * hop) sum += voice[i].toDouble() * voice[i]; sqrt(sum / hop + 1e-12) }
    }

    /** Stretches each word for as long as the voice keeps sounding, up to the next word. */
    fun holdNotes(words: List<Word>, voice: FloatArray, longest: Double = 4.0) {
        val level = loudness(voice)
        words.forEachIndexed { i, w ->
            val limit = words.getOrNull(i + 1)?.start ?: (level.size * FRAME)
            val a = (w.start / FRAME).toInt(); var b = (w.end / FRAME).toInt()
            var top = 0.0
            for (k in a..min(b, level.size - 1)) top = max(top, level[k])
            val stop = min(level.size, (min(limit, w.end + longest) / FRAME).toInt())
            while (b < stop && level[b] > 0.2 * top) b++
            w.end = max(w.start + MIN_WORD, min(limit, max(w.end, b * FRAME)))
            if (limit - w.end > 0 && limit - w.end < 0.12) w.end = limit
        }
    }

    /** Without the listening: spreads the lyrics over the parts that have sound. */
    fun roughTimes(voice: FloatArray, lines: List<List<Pair<String, String>>>): Pair<List<Word>, Set<Int>> {
        val level = loudness(voice)
        val sorted = level.sorted()
        val at95 = if (sorted.isEmpty()) 0.0 else { val p = 0.95 * (sorted.size - 1); val k = p.toInt(); sorted[k] + (p - k) * (sorted[min(k + 1, sorted.size - 1)] - sorted[k]) }
        val floor = max(1e-4, 0.25 * at95)
        var run = 0
        var heard = DoubleArray(level.size) { if (level[it] > floor) run++; run * FRAME }
        if (run == 0) heard = DoubleArray(level.size) { (it + 1) * FRAME }
        val whole = heard.lastOrNull() ?: return emptyList<Word>() to emptySet()
        val total = lines.sumOf { l -> l.sumOf { it.first.length + 1 } }
        fun left(x: Double): Int { var lo = 0; var hi = heard.size; while (lo < hi) { val m = (lo + hi) / 2; if (heard[m] < x) lo = m + 1 else hi = m }; return lo }
        fun right(x: Double): Int { var lo = 0; var hi = heard.size; while (lo < hi) { val m = (lo + hi) / 2; if (heard[m] <= x) lo = m + 1 else hi = m }; return lo }
        val words = mutableListOf<Word>(); val ends = mutableSetOf<Int>()
        var done = 0
        for (line in lines) {
            for ((roman, native) in line) {
                val k = roman.length + 1
                val a = right(done.toDouble() / total * whole) * FRAME; val b = left((done + k).toDouble() / total * whole) * FRAME
                words += Word(roman, a, max(a + MIN_WORD, b), native, 0.0)
                done += k
            }
            ends += words.size - 1
        }
        words.zipWithNext { a, b ->
            b.start = max(b.start, a.start + MIN_WORD)
            a.end = max(a.start + MIN_WORD, min(a.end, b.start))
            b.end = max(b.end, b.start + MIN_WORD)
        }
        return words to ends
    }

    /** Times (English letters, own script) words. Returns the words, which of them end a line, and how many lines were left out. */
    fun timeLines(sounds: Array<FloatArray>, lang: String, voice: FloatArray, lines: List<List<Pair<String, String>>>, partial: Boolean, isolated: Boolean, starCost: Double = Sounds.STAR_COST): Triple<List<Word>, Set<Int>, Int> {
        val spans = viterbi(sounds, lines.map { l -> l.map { Sounds.of(it.first, lang).ifEmpty { listOf(STAR) } } }, partial, starCost = starCost)
        val words = mutableListOf<Word>(); val ends = mutableSetOf<Int>()
        var skipped = 0
        lines.zip(spans) { line, found ->
            if (found.any { it == null }) { skipped++; return@zip }
            line.zip(found) { (roman, native), f -> words += Word(roman, f!!.a * FRAME, (f.b + 1) * FRAME, native, Math.rint(f.conf * 1000) / 1000) }
            ends += words.size - 1
        }
        holdNotes(words, voice, if (isolated) 4.0 else MIX_HOLD)
        return Triple(words, ends, skipped)
    }
}
