package app.varikal

import app.varikal.audio.*
import app.varikal.core.*
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import kotlin.math.*

/** Holds the sound effects against the PC program's (tools/golden_sound.py), and checks what has no copy there. */
class SoundTest {
    @get:Rule val dir = TemporaryFolder()
    private val golden = JSON.parseToJsonElement(javaClass.getResource("/golden/sound.json")!!.readText()).jsonObject

    private fun signal(): Array<FloatArray> {
        val n = 96000; var seed = 12345L
        val noise = DoubleArray(2 * n) { seed = (seed * 1103515245 + 12345) and 0x7FFFFFFF; seed / 1073741824.0 - 1 }
        return Array(2) { c -> FloatArray(n) { i ->
            val t = i / 48000.0; val m = t % .5
            var v = (1..8).sumOf { sin(2 * PI * 220 * it * t) / it } * .15 * if (m < .35) min(1.0, m * 50) else 0.0
            if (c == 1) v *= .8
            v += .01 * noise[2 * i + c]
            if (i in 30000..30002) v += .6
            if (i in 60000 until 66000) v += .3 * sin(2 * PI * 40 * (i - 60000) / 48000.0)
            v.toFloat() } }
    }

    private fun render(x: Array<FloatArray>, fx: AudioFx): Array<FloatArray> {
        val p = Project("v"); p.sounds = mutableListOf(Sound(id = "original", end = 2.0)); p.fx = fx
        val o = Output(Kitchen(dir.newFolder()) { MemPcm(x) }.sound(p, 2.0)!!, fx)
        val out = Array(2) { FloatArray(o.frames) }; val b = Array(2) { FloatArray(1000) }
        var at = 0; while (at < o.frames) { val n = min(1000, o.frames - at); o.read(at, b, n); for (c in 0..1) System.arraycopy(b[c], 0, out[c], at, n); at += n }
        return out
    }

    /** The difference compared with the wanted sound, in dB. */
    private fun off(want: JsonElement, got: Array<FloatArray>): Double {
        var e = 0.0; var s = 1e-12
        for (c in 0..1) want.jsonArray[c].jsonArray.forEachIndexed { i, w -> val v = w.jsonPrimitive.double; e += (v - got[c][i * 53]).pow(2); s += v * v }
        return 10 * log10(e / s + 1e-12)
    }

    @Test fun effectsMatch() {
        val x = signal(); val bad = mutableListOf<String>()
        for ((name, g) in golden) {
            if (g !is JsonObject) continue
            val d = off(g["y"]!!, render(x, JSON.decodeFromJsonElement(AudioFx.serializer(), g["fx"]!!)))
            println("$name: difference %.1f dB".format(d))
            if (d > -40) bad += "$name %.1f".format(d)
        }
        assertTrue("$bad", bad.isEmpty())
    }

    @Test fun loudnessMatches() = assertEquals(golden["loudness"]!!.jsonPrimitive.double, Measure.loudness(MemPcm(signal()))!!, 0.15)

    @Test fun mixMatches() {
        val x = signal(); val a = MemPcm(Array(2) { x[it].copyOf(48000) })
        val m = Mix(listOf(Sound(id = "o", end = 1.0, offset = .2, fadeOut = .3), Sound(id = "b", path = "b", begin = .5, end = 1.5, offset = .1, gain = -6.0)), 1.5) { if (it.path == "b") MemPcm(x) else a }
        assertTrue(off(golden["mix"]!!, m.all()) < -60)
    }

    private fun tone(hz: Double, n: Int) = MemPcm(Array(2) { c -> FloatArray(n) { ((if (c == 0) .4 else .2) * sin(2 * PI * hz * it / RATE)).toFloat() } })

    /** The strongest pitch, and how much of the sound is that pitch. */
    private fun pitch(x: FloatArray, at: Int): Pair<Double, Double> {
        val f = Fft(16384); val w = FloatArray(16384) { x[at + it] * (0.5 - 0.5 * cos(2 * PI * it / 16384)).toFloat() }
        val re = FloatArray(8193); val im = FloatArray(8193); f.forward(w, re, im)
        val p = DoubleArray(8193) { re[it].toDouble().pow(2) + im[it].toDouble().pow(2) }; val k = p.indices.maxBy { p[it] }
        val (a, b, c) = listOf(ln(p[k - 1] + 1e-20), ln(p[k]), ln(p[k + 1] + 1e-20))
        return (k + 0.5 * (a - c) / (a - 2 * b + c)) * RATE / 16384 to (k - 3..k + 3).sumOf { p[it] } / p.sum()
    }

    @Test fun stretchKeepsNotesAndPitchMovesThem() {
        for ((speed, up) in listOf(0.85 to 0.0, 1.2 to 0.0, 0.5 to 0.0, 2.0 to 0.0, 1.0 to 3.0, 1.0 to -5.0, 0.85 to -2.0)) {
            val y = Stretch.run(tone(440.0, 120000), dir.newFile(), speed, up)
            assertEquals((120000 / speed).roundToInt(), y.frames)
            val all = y.all(); val (hz, pure) = pitch(all[0], y.frames / 2 - 8192)
            val level = sqrt(all[0].drop(20000).take(20000).sumOf { it.toDouble() * it } / 20000) / (.4 / sqrt(2.0))
            println("speed $speed up $up: %.2f Hz, %.2f%% pure, level %.3f".format(hz, pure * 100, level))
            assertEquals(440 * 2.0.pow(up / 12), hz, 0.6); assertTrue(pure > .995); assertEquals(1.0, level, .04)
            for (i in 30000 until 30100) assertEquals("sides stay together", all[0][i] / 2, all[1][i], .004f)
        }
    }

    @Test fun stretchKeepsTime() {       // clicks must land where the new speed puts them
        val x = Array(2) { FloatArray(192000) }; for (c in x) for (k in 1..7) for (i in 0 until 400) c[k * 24000 + i] = (.7 * exp(-i / 60.0) * sin(i * .4)).toFloat()
        for (speed in listOf(.8, 1.25)) {
            val y = Stretch.run(MemPcm(x), dir.newFile(), speed, 0.0).all()[0]
            for (k in 1..7) { val want = k * 24000 / speed; val a = (want - 3000).toInt(); val at = (a until min(y.size, a + 6000)).maxBy { abs(y[it]) }
                assertEquals("click $k at speed $speed", want, at.toDouble(), 700.0) }
        }
    }

    @Test fun offsetIsFound() {
        val r = java.util.Random(1); val song = FloatArray(16000 * 20); var env = 0f
        for (i in song.indices) { if (i % 5333 == 0) env = r.nextFloat(); env *= .9997f; song[i] = env * r.nextGaussian().toFloat() * .3f }
        val (by, sure) = Measure.offset(song, FloatArray(16000 * 8) { song[it + 52345] * .4f + r.nextGaussian().toFloat() * .01f })
        assertEquals(52345 / 16000.0, by, 2e-4); assertTrue(sure > .8)
        assertTrue(Measure.offset(song, FloatArray(16000 * 8) { r.nextGaussian().toFloat() * .1f }).second < .3)
    }

    @Test fun filesHoldWhatWasWritten() {
        val x = signal()
        for (float in listOf(true, false)) { val f = PcmWriter(dir.newFile(), float).use { it.write(x); it.finish() }
            assertEquals(96000, f.frames); val y = f.all(-10, 96020); assertEquals(0f, y[0][5]); for (i in 0 until 96000 step 97) assertEquals(x[1][i], y[1][i + 10], 2e-5f) }
        val m = tone(1000.0, 48000).mono(16000); assertEquals(16000, m.size); assertEquals(.3, m.drop(100).take(1000).max().toDouble(), .01)
        assertTrue("nothing folds back", tone(11000.0, 48000).mono(16000).drop(100).take(15000).max() < .002)
        assertEquals(44100, tone(1000.0, 48000).mono(44100).size)
    }
}
