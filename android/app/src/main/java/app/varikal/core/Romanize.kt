package app.varikal.core

import java.text.Normalizer

/** Writes Malayalam, Tamil and Hindi in English letters, the way people type them. Nothing is translated. */
object Romanizer {
    private val BLOCKS = mapOf("hi" to 0x0900..0x097F, "ta" to 0x0B80..0x0BFF, "ml" to 0x0D00..0x0D7F)
    internal val CONS = mapOf("ml" to CONS_ML, "ta" to CONS_TA, "hi" to CONS_HI)
    private val CONJ = mapOf("ml" to CONJ_ML, "ta" to CONJ_TA, "hi" to CONJ_HI)
    internal val IND = mapOf("ml" to IND_ML, "ta" to IND_TA, "hi" to IND_HI)
    internal val DEP = mapOf("ml" to DEP_ML, "ta" to DEP_TA, "hi" to DEP_HI)
    private val WORDS = mapOf("ml" to WORDS_ML, "ta" to WORDS_TA, "hi" to WORDS_HI)
    private val VIRAMA = mapOf("ml" to "്", "ta" to "்", "hi" to "्")
    internal val NASAL = setOf("ം", "ं", "ँ")
    private const val LABIALS = "പഫബഭമपफबभम"
    private val DIGITS = buildMap { for (b in listOf(0x0966, 0x0BE6, 0x0D66)) for (n in 0..9) put((b + n).toChar().toString(), n.toString()) }
    private val TA_CH = listOf("சின்ன", "செல்ல", "செல்வ", "சென்னை", "சந்திர", "சக்கர", "சித்திர", "சிட்டு", "சிக்கு")

    fun block(lang: String) = BLOCKS.getValue(lang)

    /** The language whose script appears most in [text]; null for English letters. */
    fun scriptOf(text: String): String? =
        BLOCKS.mapValues { (_, r) -> text.count { it.code in r } }.maxBy { it.value }.takeIf { it.value > 0 }?.key

    fun normalize(text: String): String {
        var t = Normalizer.normalize(text, Normalizer.Form.NFC)
        "നരലളണക".zip("ൻർൽൾൺൿ") { base, chillu -> t = t.replace("$base്\u200d", chillu.toString()) }
        return t.replace("\u200d", "").replace("\u200c", "")
    }

    private class Part(val kind: Char, val src: String, var roman: String)      // Consonants, Vowel, Nasal, X for the rest

    private fun parts(word: String, lang: String): MutableList<Part> {
        val cons = CONS.getValue(lang); val conj = CONJ.getValue(lang)
        val ind = IND.getValue(lang); val dep = DEP.getValue(lang); val vir = VIRAMA.getValue(lang)
        val out = mutableListOf<Part>()
        var i = 0
        fun at(k: Int) = if (k < word.length) word[k].toString() else ""
        while (i < word.length) {
            val ch = at(i)
            var cluster = listOf(3, 2).map { word.substring(i, minOf(word.length, i + it)) }.firstOrNull { it in conj }
            if (cluster == null && ch in cons) cluster = ch
            if (cluster != null) {
                var roman = conj[cluster]?.ifEmpty { null } ?: cons.getValue(cluster)
                i += cluster.length
                if (lang == "hi" && at(i) == "़") { roman = NUKTA[cluster] ?: roman; cluster += "़"; i++ }
                out += Part('C', cluster, roman)
                if (at(i) == vir) {
                    i++
                    if (lang == "ml" && i == word.length) out += Part('V', vir, "u")
                    continue
                }
                if (at(i) in dep) {
                    val sign = at(i)
                    out += Part('V', sign, dep.getValue(sign))
                    i++
                    if (lang == "ml" && sign == "ു" && at(i) == vir) i++
                } else out += Part('V', "", "a")
                continue
            }
            out += when {
                ch in ind -> Part('V', ch, ind.getValue(ch))
                ch in CHILLU -> Part('C', ch, CHILLU.getValue(ch))
                ch in NASAL -> Part('N', ch, "n")
                ch == "ஃ" -> Part('C', ch, "")
                ch == "ഃ" || ch == "ः" -> Part('C', ch, "h")
                else -> Part('X', ch, DIGITS[ch] ?: if (ch[0].code < 0x0900) ch else "")
            }
            i++
        }
        return out
    }

    /** Hindi leaves many written a's unsaid: धड़कन is dhadkan. */
    private fun dropSchwas(p: List<Part>) {
        val vowels = p.indices.filter { p[it].kind == 'V' }
        if (vowels.size < 2) return
        fun onset(v: Int): Int { var k = v - 1; while (k >= 0 && p[k].kind == 'C') k--; return v - 1 - k }
        val last = vowels.last()
        if (last == p.size - 1 && p[last].src.isEmpty() && !(onset(last) > 1 && p[last - 1].src in setOf("र", "य", "व", "ल"))) p[last].roman = ""
        for (at in vowels.size - 2 downTo 1) {
            val v = vowels[at]; val before = vowels[at - 1]; val after = vowels[at + 1]
            if (p[v].src.isEmpty() && p[v].roman.isNotEmpty() && p[before].roman.isNotEmpty() && p[after].roman.isNotEmpty() &&
                onset(v) == 1 && onset(after) == 1 && p.subList(before, after).all { it.kind != 'N' }) p[v].roman = ""
        }
    }

    private fun hindi(p: List<Part>, i: Int, roman: String): String {
        val x = p[i]; val prev = p.getOrNull(i - 1); val nxt = p.getOrNull(i + 1); val after = p.getOrNull(i + 2)
        if (x.kind == 'V' && x.src.isEmpty() && roman.isNotEmpty() && nxt?.src == "ह" && p.subList(0, i).none { it.kind == 'V' } &&
            (after == null || after.src.isEmpty() || after.kind == 'C')) return "e"
        if (x.kind == 'V' && x.src == "े" && nxt?.kind == 'N' && after == null) return "ei"
        if (x.kind == 'V' && x.src in IND_HI && prev?.kind == 'V') {
            if (x.src == "ए" && prev.src in setOf("", "ा", "आ", "ि")) return "ye"
            if (x.src == "ई" && (prev.src.isEmpty() || (prev.src in setOf("ा", "आ") && p.subList(0, maxOf(0, i - 1)).none { it.kind == 'V' }))) return "yi"
            if (x.src == "ऊ") return "u"
        }
        if (x.kind == 'C' && x.src == "व" && prev != null && prev.kind in "CV" && prev.src != "र" && nxt != null && nxt.roman.isNotEmpty() &&
            (nxt.src == "ा" || (nxt.src.isEmpty() && (prev.kind == 'C' || prev.src in setOf("ा", "आ"))))) return "w"
        if (x.src == "छ" && prev != null && nxt != null && nxt.roman.isEmpty()) return "ch"
        return roman
    }

    private fun tamil(word: String, p: List<Part>, i: Int, roman: String): String {
        val x = p[i]; val prev = p.getOrNull(i - 1); val last = p.size - 1
        if (i == 0 && x.src == "ச" && TA_CH.any { word.startsWith(it) }) return "ch"
        if (x.src == "ய" && i == last && prev != null && prev.roman in setOf("aa", "o", "e")) return "i"
        if (x.roman == "aa" && i == last - 1 && p[last].src in setOf("ய", "ன", "ள", "ல", "ர")) return "aa"
        return roman
    }

    private fun spell(word: String, lang: String): String {
        val p = parts(word, lang)
        if (lang == "hi") dropSchwas(p)
        var vowel = 0
        val out = StringBuilder()
        p.forEachIndexed { i, x ->
            val prev = p.getOrNull(i - 1); val nxt = p.getOrNull(i + 1)
            var roman = x.roman
            val final = nxt == null || nxt.kind == 'X'
            when (x.kind) {
                'V' -> {
                    val first = vowel == 0
                    val closing = lang == "hi" && !final && p.drop(i + 1).none { it.kind == 'V' && it.roman.isNotEmpty() }
                    if (roman == "aa" && !closing && (!first || (final && lang == "hi"))) roman = "a"
                    else if (roman == "ee" && final && (!first || lang == "hi")) roman = "i"
                    else if (roman == "oo" && final && (!first || lang == "hi")) roman = "u"
                    vowel++
                }
                'C' -> {
                    val afterVowel = prev != null && prev.kind in "VN"
                    val beforeVowel = nxt?.kind == 'V'
                    if (lang == "ml" && x.src == "ട" && afterVowel && beforeVowel) roman = "d"
                    else if (lang == "ta") {
                        val soft = afterVowel || (prev != null && prev.src in setOf("ய", "ர", "ல", "ள", "ழ", "ன", "ண", "ம"))
                        if (x.src in VOICED && soft && beforeVowel) roman = VOICED.getValue(x.src)
                        else if (x.src == "ப" && prev?.src == "ஃ") roman = "f"
                    }
                    if (prev?.kind == 'C' && lang != "hi" && roman.length == 2 && roman[0] == roman[1]) roman = roman.take(1)
                }
                'N' -> {
                    val labial = nxt != null && nxt.src.isNotEmpty() && nxt.src[0] in LABIALS
                    roman = if (labial || (lang == "ml" && final)) "m" else "n"
                }
            }
            if (lang == "hi") {
                roman = hindi(p, i, roman)
                if (x.roman == "aa" && nxt != null && nxt.src in setOf("ई", "ऊ") && nxt.kind == 'V') roman = "aa"
            } else if (lang == "ta") roman = tamil(word, p, i, roman)
            out.append(roman)
        }
        return out.toString()
    }

    private fun letter(c: Char) = c == '_' || c.isLetterOrDigit() || BLOCKS.values.any { c.code in it }

    fun word(token: String): String {
        val t = normalize(token)
        val a = t.indexOfFirst(::letter)
        if (a < 0) return t
        val b = t.indexOfLast(::letter) + 1
        val head = t.substring(0, a)
        var core = t.substring(a, b); var tail = t.substring(b)
        val bare = core.trimEnd('।', '॥')
        if (bare.length < core.length) { core = bare; tail = "." }
        val lang = scriptOf(core) ?: return head + core + tail
        return head + (WORDS.getValue(lang)[core] ?: spell(core, lang)) + tail
    }

    fun text(text: String) = text.lines().joinToString("\n") { l -> l.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ") { word(it) } }
}
