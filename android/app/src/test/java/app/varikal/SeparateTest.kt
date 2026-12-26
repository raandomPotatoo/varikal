package app.varikal

import app.varikal.audio.MemPcm
import app.varikal.speech.Separate
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.log10

/** SEPARATE_MODEL is the separating file; SEPARATE_PARTS a folder with voice.raw and music.raw, 48 kHz stereo 16 bit, which are mixed and taken apart again. */
class SeparateTest {
    private fun raw(f: File): Array<FloatArray> { val b = ByteBuffer.wrap(f.readBytes()).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer(); val n = b.remaining() / 2; return Array(2) { c -> FloatArray(n) { b.get(it * 2 + c) / 32768f } } }

    @Test fun takesTheSingerOut() {
        val model = System.getenv("SEPARATE_MODEL"); val parts = System.getenv("SEPARATE_PARTS"); assumeTrue(model != null && parts != null)
        val voice = raw(File(parts, "voice.raw")); val music = raw(File(parts, "music.raw")); val n = minOf(voice[0].size, music[0].size)
        val song = Array(2) { c -> FloatArray(n) { (voice[c][it] + music[c][it]).coerceIn(-1f, 1f) } }
        val a = File.createTempFile("singer", ".s16"); val b = File.createTempFile("music", ".s16"); val t = System.nanoTime()
        // Other tests ran in this process too, so only what comes on top counts.
        fun memory(what: String) = File("/proc/self/status").readLines().first { it.startsWith(what) }.filter { it.isDigit() }.toLong() / 1000
        System.gc(); File("/proc/self/clear_refs").writeText("5"); val before = memory("VmRSS")
        Separate.Demucs(File(model!!)).use { Separate.run(MemPcm(song), it, a, b) }; val took = (System.nanoTime() - t) / 1e9
        // How much louder the wanted part is than everything that is wrong with it.
        fun clean(want: Array<FloatArray>, got: Array<FloatArray>): Double { var s = 0.0; var e = 0.0; for (c in 0..1) for (i in 0 until n) { val w = want[c][i].toDouble(); val d = got[c][i] - w; s += w * w; e += d * d }; return 10 * log10(s / e) }
        val v = clean(voice, raw(a)); val m = clean(music, raw(b)); val peak = memory("VmHWM") - before
        println("singer $v dB, music $m dB, ${n / 48000.0} s of song in $took s, $peak MB more memory"); assertTrue(v > 12 && m > 12); assertTrue("$peak MB is too much for a phone", peak < 1500); a.delete(); b.delete()
    }
}
