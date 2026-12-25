package app.varikal.speech

import app.varikal.core.CHILLU
import app.varikal.core.Romanizer
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.max

/**
 * A small set of sounds that both the listening model's letters and English-letter spellings fold into.
 * People spell the same word many ways, so "njaan", "njan" and ഞാൻ must all become the same row of sounds.
 */
object Sounds {
    private val NAMES = listOf("-", "K", "C", "T", "P", "N", "M", "Y", "R", "L", "V", "S", "H", "a", "A", "I", "E", "O", "U")
    private val AT = NAMES.withIndex().associate { it.value to it.index }
    val SIZE = NAMES.size
    const val STAR_COST = -2.9
    private const val UNHEARD = 2.0         // price of a vowel nobody hears

    private val LETTER = buildMap {
        for ((s, k) in listOf("kgq" to "K", "cjzx" to "C", "td" to "T", "pbf" to "P", "n" to "N", "m" to "M", "y" to "Y", "r" to "R", "l" to "L", "vw" to "V", "s" to "S", "h" to "H"))
            for (c in s) put(c, k)
        put('A', "A"); put('i', "I"); put('e', "E"); put('o', "O"); put('u', "U")
    }
    private val NEAR = listOf(Triple("N", "M", .3), Triple("T", "S", .2), Triple("C", "S", .4), Triple("T", "R", .1), Triple("a", "A", .7),
        Triple("I", "E", .3), Triple("U", "O", .3), Triple("V", "U", .2), Triple("Y", "I", .3)).map { Triple(AT.getValue(it.first), AT.getValue(it.second), it.third) }

    private val FOLDS = listOf("[^a-z]" to "", "zh" to "l", "ch" to "c", "sh" to "s", "ng" to "n").map { Regex(it.first) to it.second }
    private val FOLDS2 = listOf("(?<=[kgcjtdpb])h" to "", "aa+" to "A", "ee+|ii+|ea" to "i", "oo+" to "u", "ai|ei|ae|ay" to "e", "au|ou" to "o", "(.)\\1+" to "$1").map { Regex(it.first) to it.second }

    /** An English-letter word as a row of sounds. */
    fun of(roman: String, lang: String): List<Int> {
        var s = roman.lowercase()
        for ((p, r) in FOLDS) s = p.replace(s, r)
        if (lang != "hi") s = s.replace("nj", "n")
        for ((p, r) in FOLDS2) s = p.replace(s, r)
        val out = mutableListOf<Int>()
        s.forEachIndexed { i, c ->
            val k = if (c == 'a') (if (i == 0) "a" else null) else LETTER[c]
            if (k != null && out.lastOrNull() != AT[k]) out += AT.getValue(k)
        }
        return out
    }

    /** The sound a letter of the language's own script stands for; 0 for none. */
    fun ofLetter(ch: String, lang: String): Int {
        val roman = Romanizer.CONS.getValue(lang)[ch] ?: CHILLU[ch].takeIf { lang == "ml" }
        if (roman != null) return of(roman, lang).firstOrNull() ?: 0
        Romanizer.IND.getValue(lang)[ch]?.let { v -> return if (v == "a") AT.getValue("a") else of("k$v", lang).getOrNull(1) ?: AT.getValue("a") }
        Romanizer.DEP.getValue(lang)[ch]?.let { v -> return of("k$v", lang).getOrNull(1) ?: 0 }
        return if (ch in Romanizer.NASAL) AT.getValue(if (lang == "ml") "M" else "N") else 0
    }

    /** Turns letter probabilities (as logarithms) into sound probabilities. */
    fun fold(letters: Array<FloatArray>, names: List<String>, lang: String): Array<FloatArray> {
        val to = IntArray(names.size) { ofLetter(names[it], lang) }
        val vowels = listOf("a", "A", "I", "E", "O", "U").map { AT.getValue(it) }
        return Array(letters.size) { t ->
            val q = DoubleArray(SIZE)
            for (k in names.indices) q[to[k]] += exp(letters[t][k].toDouble())
            val s = q.copyOf()
            for ((a, b, w) in NEAR) { s[a] += w * q[b]; s[b] += w * q[a] }
            for (v in vowels) s[v] = max(s[v], s[0] * exp(-UNHEARD))
            FloatArray(SIZE) { ln(s[it] + 1e-6).toFloat() }
        }
    }
}
