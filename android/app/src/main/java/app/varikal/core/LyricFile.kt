package app.varikal.core

import java.util.Locale
import kotlin.math.max
import kotlin.math.min

/** Timed lyrics as text: Varikal's own format, SRT and LRC. The same files as the PC program's. */
object LyricFile {
    class Problem(message: String) : Exception(message)

    private const val TIME = "(?:(\\d+):)?(\\d{1,3}):(\\d{1,2}(?:[.,]\\d{1,3})?)"
    private val CUE = Regex("^\\[\\s*$TIME\\s*-+>\\s*$TIME\\s*]$")
    private val STAMP = Regex("<\\s*$TIME\\s*>")
    private val SPACE = Regex("\\s+")
    private fun split(s: String) = s.split(SPACE).filter { it.isNotEmpty() }
    private fun secs(g: List<String>) = (g[0].ifEmpty { "0" }).toInt() * 3600 + g[1].toInt() * 60 + g[2].replace(',', '.').toDouble()

    fun clock(t: Double, sep: String = ".", hours: Boolean = false): String {
        val all = max(0L, Math.rint(t * 1000).toLong())
        val h = all / 3_600_000; val m = all / 60_000 % 60; val s = all / 1000 % 60; val ms = all % 1000
        return if (hours || h > 0) String.format(Locale.ROOT, "%02d:%02d:%02d%s%03d", h, m, s, sep, ms)
        else String.format(Locale.ROOT, "%02d:%02d%s%03d", m, s, sep, ms)
    }

    fun dump(cues: List<Cue>, language: String = ""): String {
        val out = mutableListOf("""
            # Varikal timed lyrics${if (language.isEmpty()) "" else " ($language)"}
            # Edit freely and save; Varikal reloads this file when it changes.
            #
            # [caption start --> caption end]
            # <word start>word <word start>word      a stamp on its own ends the word before it
            # = the same words in their own script   (optional)
            # " / " starts a new line on screen
        """.trimIndent() + "\n")
        for (c in cues) {
            out += "[${clock(c.start)} --> ${clock(c.end)}]"
            out += buildList {
                c.words.forEachIndexed { i, w ->
                    add("<${clock(w.start)}>${w.text.replace('<', '‹').replace('>', '›')}")
                    val next = c.words.getOrNull(i + 1)?.start ?: c.end
                    if (next - w.end > 0.01) add("<${clock(w.end)}>")
                    if (w.br && i + 1 < c.words.size) add("/")
                }
            }.joinToString(" ")
            if (c.words.any { it.native.isNotEmpty() }) out += "= " + c.words.joinToString(" ") { it.native.ifEmpty { "_" } }
            out += ""
        }
        return out.joinToString("\n")
    }

    fun parse(text: String): List<Cue> {
        val cues = mutableListOf<Cue>()
        val lines = text.removePrefix("\uFEFF").lines()
        var i = 0
        while (i < lines.size) {
            val line = lines[i++].trim()
            if (line.isEmpty() || line.startsWith("#")) continue
            val g = CUE.find(line)?.groupValues?.drop(1) ?: throw Problem("Line $i: expected a time like [00:12.340 --> 00:15.900], found “${line.take(40)}”")
            val start = secs(g.take(3)); val end = secs(g.drop(3))
            if (end <= start) throw Problem("Line $i: the caption ends before it starts")
            val body = mutableListOf<String>()
            var native = ""
            while (i < lines.size) {
                val l = lines[i].trim()
                if (l.isEmpty() || l.startsWith("[")) break
                i++
                if (l.startsWith("=")) native = l.drop(1).trim() else if (!l.startsWith("#")) body += l
            }
            val words = words(body.joinToString(" / "), start, end)
            if (words.isEmpty()) continue
            val natives = split(native)
            if (natives.size == words.size) words.zip(natives) { w, n -> w.native = if (n == "_") "" else n }
            cues += Cue(words, start, end).apply { fitWords() }
        }
        return cues.sortedBy { it.start }
    }

    private fun words(body: String, start: Double, end: Double): MutableList<Word> {
        val pieces = mutableListOf<Pair<Double?, String>>()
        var pos = 0; var stamp: Double? = null
        for (m in STAMP.findAll(body)) {
            pieces += stamp to body.substring(pos, m.range.first)
            stamp = secs(m.groupValues.drop(1)); pos = m.range.last + 1
        }
        pieces += stamp to body.substring(pos)
        val words = mutableListOf<Word>()
        val fixed = mutableListOf<BooleanArray>()           // were start and end written in the file?
        for ((at, chunk) in pieces) {
            val tokens = split(chunk)
            if (at != null && tokens.none { it != "/" } && words.isNotEmpty()) { words.last().end = at; fixed.last()[1] = true }
            var first = true
            for (tok in tokens) {
                if (tok == "/") { words.lastOrNull()?.br = true; continue }
                val known = first && at != null
                words += Word(tok, if (known) at!! else 0.0, 0.0)
                fixed += booleanArrayOf(known, false)
                first = false
            }
        }
        if (words.isEmpty()) return words
        words.last().br = false
        var i = 0
        while (i < words.size) {            // fill in the times that were not written, run by run
            var j = i + 1
            while (j < words.size && !fixed[j][0] && !fixed[j - 1][1]) j++
            val t0 = if (fixed[i][0]) words[i].start else if (i > 0) words[i - 1].end else start
            val t1 = if (fixed[j - 1][1]) words[j - 1].end else if (j < words.size && fixed[j][0]) words[j].start else end
            Cue(words.subList(i, j), t0, max(t1, t0 + MIN_WORD * (j - i))).retimeEvenly()
            i = j
        }
        return words
    }

    fun dumpSrt(cues: List<Cue>) = cues.mapIndexed { n, c -> "${n + 1}\n${clock(c.start, ",", true)} --> ${clock(c.end, ",", true)}\n${c.text}\n" }.joinToString("\n")

    fun parseSrt(text: String): List<Cue> {
        val stamp = Regex("$TIME\\s*-->\\s*$TIME")
        return text.removePrefix("\uFEFF").replace("\r\n", "\n").split(Regex("\\n\\s*\\n")).mapNotNull { block ->
            val m = stamp.find(block) ?: return@mapNotNull null
            val g = m.groupValues.drop(1)
            val rest = block.substring(m.range.last + 1).replace(Regex("<[^>]+>|\\{[^}]+\\}"), "")
            even(rest.substringAfter("\n", ""), secs(g.take(3)), secs(g.drop(3)))
        }
    }

    private fun even(body: String, start: Double, end: Double): Cue? {
        val words = mutableListOf<Word>()
        for (line in body.trim().lines()) { split(line).forEach { words += Word(it, 0.0, 0.0) }; words.lastOrNull()?.br = true }
        if (words.isEmpty() || end <= start) return null
        words.last().br = false
        return Cue(words, start, end).apply { retimeEvenly() }
    }

    fun dumpLrc(cues: List<Cue>): String {
        fun lrc(t: Double): String { val cs = Math.rint(t * 100).toLong(); return String.format(Locale.ROOT, "%02d:%02d.%02d", cs / 6000, cs / 100 % 60, cs % 100) }
        return cues.joinToString("\n") { c -> "[${lrc(c.start)}]" + c.words.joinToString(" ") { "<${lrc(it.start)}>${it.text}" } } + "\n"
    }

    fun parseLrc(text: String): List<Cue> {
        val rows = text.removePrefix("\uFEFF").lines().flatMap { line ->
            val body = line.replace(Regex("\\[[^]]*]"), "").trim()
            Regex("\\[$TIME]").findAll(line).map { secs(it.groupValues.drop(1)) to body }
        }.sortedWith(compareBy({ it.first }, { it.second }))
        return rows.mapIndexedNotNull { i, (t, body) ->
            if (body.isEmpty()) return@mapIndexedNotNull null
            val limit = t + 1.0 + 0.5 * split(body.replace(STAMP, " ")).size
            val end = if (i + 1 < rows.size) min(limit, rows[i + 1].first) else limit
            if (end <= t) return@mapIndexedNotNull null
            words(body, t, end).takeIf { it.isNotEmpty() }?.let { w -> Cue(w, t, end).apply { fitWords() } }
        }
    }

    fun load(name: String, text: String): List<Cue> = when {
        name.lowercase().endsWith(".srt") -> parseSrt(text)
        name.lowercase().endsWith(".lrc") -> parseLrc(text)
        else -> parse(text)
    }

    fun isTimed(name: String, text: String) =
        name.lowercase().let { it.endsWith(".srt") || it.endsWith(".lrc") } || text.lines().any { CUE.matches(it.trim()) }
}

/** Groups timed words into captions that suit a phone screen. */
object Segment {
    private const val GAP = 0.65        // a pause this long starts a new caption
    private const val LINGER = 0.25     // a caption stays this long after its last word

    fun build(words: List<Word>, maxWords: Int = 6, maxChars: Int = 30, lineEnds: Set<Int> = emptySet()): MutableList<Cue> {
        val groups = mutableListOf<List<Word>>()
        var now = mutableListOf<Word>()
        words.forEachIndexed { i, w ->
            if (now.isNotEmpty() && w.start - now.last().end > GAP) { groups += now; now = mutableListOf() }
            now += w
            if (i in lineEnds) { groups += now; now = mutableListOf() }
        }
        if (now.isNotEmpty()) groups += now
        val cues = groups.flatMap { halve(it, maxWords, maxChars) }.map { Cue.of(it) }.toMutableList()
        cues.forEachIndexed { i, c ->
            val limit = cues.getOrNull(i + 1)?.start ?: (c.end + LINGER)
            c.end = max(c.end, min(c.end + LINGER, limit))
        }
        return cues
    }

    private fun halve(words: List<Word>, maxWords: Int, maxChars: Int): List<List<Word>> {
        val chars = words.sumOf { it.text.length + 1 } - 1
        if (words.size < 2 || (words.size <= maxWords && chars <= maxChars)) return listOf(words)
        val mid = chars / 2.0
        var best = Double.MAX_VALUE; var cut = 1; var seen = 0
        for (i in 1 until words.size) {
            seen += words[i - 1].text.length + 1
            val cost = kotlin.math.abs(seen - mid) - 25 * min(0.4, max(0.0, words[i].start - words[i - 1].end))
            if (cost < best) { best = cost; cut = i }
        }
        return halve(words.take(cut), maxWords, maxChars) + halve(words.drop(cut), maxWords, maxChars)
    }

    fun split(c: Cue, t: Double): Pair<Cue, Cue>? {
        if (c.words.size < 2) return null
        val k = (1 until c.words.size).minBy { kotlin.math.abs(c.words[it].start - t) }
        val left = c.words.take(k).toMutableList(); val right = c.words.drop(k).toMutableList()
        left.last().br = false
        return Cue(left, c.start, right[0].start, style = c.style, edited = c.edited) to Cue(right, right[0].start, c.end, style = c.style, edited = c.edited)
    }

    fun merge(cues: List<Cue>): Cue {
        val all = cues.sortedBy { it.start }
        return Cue(all.flatMap { it.words }.toMutableList(), all[0].start, all.maxOf { it.end }, style = all[0].style, edited = all.any { it.edited }).apply { fitWords() }
    }
}
