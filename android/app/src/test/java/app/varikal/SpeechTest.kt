package app.varikal

import app.varikal.core.*
import app.varikal.speech.*
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.Parameterized
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs

/**
 * Listens with the real model. Runs only where it has been fetched:
 * SPEECH_MODEL is the listening file, SPEECH_CLIPS a folder with ml_in, ta_in and hi_in, each with 16 kHz .wav and .txt pairs,
 * and SPEECH_VOICE a folder with the practice songs' voices, voice_ml.wav and so on.
 */
@RunWith(Parameterized::class)
class SpeechTest(private val lang: String) {
    companion object { @JvmStatic @Parameterized.Parameters(name = "{0}") fun langs() = listOf("ml", "ta", "hi") }
    private val letters = Listener.letters(File("src/main/assets/speech/letters.txt").readText())
    private fun need(name: String) = File(System.getenv(name) ?: "none").also { assumeTrue("$name is not here", it.exists()) }

    private fun wav(f: File): FloatArray { val b = ByteBuffer.wrap(f.readBytes()).order(ByteOrder.LITTLE_ENDIAN); var at = 12; var ch = 1; var rate = 16000; var kind = 1; var bits = 16
        while (true) { val id = b.getInt(at); val n = b.getInt(at + 4); at += 8
            if (id == 0x20746d66) { kind = b.getShort(at).toInt(); ch = b.getShort(at + 2).toInt(); rate = b.getInt(at + 4); bits = b.getShort(at + 14).toInt() }
            if (id == 0x61746164) { val w = bits / 8; val x = FloatArray(minOf(n, b.capacity() - at) / w / ch) { i -> val p = at + i * w * ch; when { bits == 16 -> b.getShort(p) / 32768f; bits == 32 && kind != 1 -> b.getFloat(p); bits == 24 -> (b.getInt(p - 1) shr 8) / 8388608f; else -> b.getInt(p) / 2147483648f } }
                val k = rate / 16000; assertEquals(0, rate % 16000); return if (k == 1) x else FloatArray(x.size / k) { i -> var s = 0f; for (j in 0 until k) s += x[i * k + j]; s / k } }
            at += n + (n and 1) } }

    private fun wrong(a: String, b: String): Int { var p = IntArray(b.length + 1) { it }; for (i in 1..a.length) { val q = IntArray(b.length + 1); q[0] = i; for (j in 1..b.length) q[j] = minOf(p[j] + 1, q[j - 1] + 1, p[j - 1] + if (a[i - 1] == b[j - 1]) 0 else 1); p = q }; return p[b.length] }

    @Test fun writesDownSpeech() {
        val model = need("SPEECH_MODEL"); val clips = File(need("SPEECH_CLIPS"), "${lang}_in").listFiles()!!.filter { it.extension == "wav" }.sortedBy { it.name }.take(4)
        Listener(model, letters, lang, 2).use { l -> var bad = 0; var all = 0; var sec = 0.0; var took = 0.0
            for (f in clips) { val x = wav(f); val t = System.nanoTime(); val said = Listener.words(l.hear(x), l.names).joinToString(" ") { it.text }; took += (System.nanoTime() - t) / 1e9; sec += x.size / 16000.0
                val keep = { s: String -> s.filter { it.isLetter() || it.category == CharCategory.NON_SPACING_MARK || it.category == CharCategory.COMBINING_SPACING_MARK } }; val want = keep(File(f.path.replace(".wav", ".txt")).readText().trim().split("\n")[0]); bad += wrong(keep(said), want); all += want.length }
            println("SPEECH $lang letters wrong %.1f %%, %.1f times real time".format(100.0 * bad / all, sec / took)); assertTrue(bad < all * .25) } }

    /** The practice songs were made note by note, so the true time of every word is known. */
    @Test fun timesPastedLyrics() {
        val model = need("SPEECH_MODEL"); val voice = wav(File(need("SPEECH_VOICE"), "voice_$lang.wav"))
        val song = Json.parseToJsonElement(File("../../varikal/assets/example/songs.json").readText()).jsonObject.getValue(lang).jsonArray.map { l -> l.jsonArray.map { it.jsonArray } }
        val lines = song.map { l -> l.map { it[0].jsonPrimitive.content to it[1].jsonPrimitive.content } }; val truth = song.flatten().map { it[2].jsonPrimitive.double }
        Listener(model, letters, lang, 2).use { l -> val sounds = Sounds.fold(l.hear(voice), l.names, lang)
            val (words, _, skipped) = Align.timeLines(sounds, lang, voice, lines, false, true); assertEquals(0, skipped); assertEquals(truth.size, words.size)
            val off = words.map { it.start }.zip(truth) { a, b -> abs(a - b) }; println("SPEECH $lang word starts: middle %.0f ms, worst %.0f ms, within 200 ms %d of %d".format(off.sorted()[off.size / 2] * 1000, off.max() * 1000, off.count { it <= .2 }, off.size))
            assertTrue("$off", off.count { it <= .3 } >= off.size * .8)
        }
    }

    /** Lyrics of which only the middle is sung: the rest must be left out, and what is sung must be found. */
    @Test fun leavesOutWhatIsNotSung() {
        val model = need("SPEECH_MODEL"); val all = File(need("SPEECH_CLIPS"), "${lang}_in").listFiles()!!.filter { it.extension == "wav" }.sortedBy { it.length() }
        val sung = all.take(3); val other = all.drop(3).take(2); val gap = FloatArray(8000)
        fun lines(f: File) = File(f.path.replace(".wav", ".txt")).readText().trim().split("\n")[0].split(" ").filter { w -> w.any { it.isLetter() } }.map { (if (Romanizer.scriptOf(it) != null) Romanizer.word(it) else it) to it }.chunked(5)
        val clips = sung.map(::wav); val voice = clips.fold(FloatArray(0)) { a, x -> a + x + gap }
        Listener(model, letters, lang, 2).use { l -> val sounds = Sounds.fold(l.hear(voice), l.names, lang)
            val real = sung.map(::lines); val text = lines(other[0]) + real.flatten() + lines(other[1]); val owner = List(lines(other[0]).size) { -1 } + real.flatMapIndexed { i, r -> r.map { i } } + List(lines(other[1]).size) { -1 }
            val spans = Align.viterbi(sounds, text.map { x -> x.map { Sounds.of(it.first, lang).ifEmpty { listOf(Align.STAR) } } }, true, starCost = Sounds.STAR_COST)
                val edge = clips.runningFold(0.0) { a, x -> a + (x.size + 8000) / 16000.0 }; var found = 0; var right = 0; var extra = 0
                spans.zip(owner) { sp, o -> for (w in sp) if (w != null) { if (o < 0) extra++ else { found++; val at = w.a * Align.FRAME; if (at >= edge[o] - .2 && at < edge[o + 1]) right++ } } }
                val real2 = text.zip(owner).filter { it.second >= 0 }.sumOf { it.first.size }; println("SPEECH $lang partly sung: of $real2 sung words $right in place, $found found; $extra of ${text.sumOf { it.size } - real2} others wrongly placed"); assertEquals(0, extra); assertTrue(right >= real2 * .7) } }
}
