package app.varikal.audio

import app.varikal.core.AudioFx
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.math.tan
import kotlin.math.tanh

fun db(x: Double) = 10.0.pow(x / 20)

/** One effect that works as the sound goes by. */
interface Effect { fun run(x: Array<FloatArray>, at: Int, n: Int) }

private class Gain(val g: Float) : Effect {
    override fun run(x: Array<FloatArray>, at: Int, n: Int) { for (c in x) for (i in at until at + n) c[i] *= g }
}

private class Drive(val g: Float) : Effect {
    override fun run(x: Array<FloatArray>, at: Int, n: Int) { for (c in x) for (i in at until at + n) c[i] = tanh(c[i] * g) }
}

/** A tone filter with two samples of memory. */
class Biquad(b0: Double, b1: Double, b2: Double, a0: Double, a1: Double, a2: Double) : Effect {
    private val k = doubleArrayOf(b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)
    private val m = Array(2) { DoubleArray(2) }
    override fun run(x: Array<FloatArray>, at: Int, n: Int) {
        val (b0, b1, b2, a1, a2) = k
        for (c in 0..1) {
            val d = x[c]; var s1 = m[c][0]; var s2 = m[c][1]
            for (i in at until at + n) { val v = d[i].toDouble(); val y = b0 * v + s1; s1 = b1 * v - a1 * y + s2; s2 = b2 * v - a2 * y; d[i] = y.toFloat() }
            m[c][0] = if (abs(s1) < 1e-20) 0.0 else s1; m[c][1] = if (abs(s2) < 1e-20) 0.0 else s2
        }
    }

    companion object {
        fun highpass(hz: Double): Biquad { val n = tan(PI * hz / RATE); return Biquad(1.0, -1.0, 0.0, n + 1, n - 1, 0.0) }
        fun peak(hz: Double, gain: Double, q: Double): Biquad {
            val a = 10.0.pow(gain / 40); val w = 2 * PI * hz / RATE; val al = sin(w) / (2 * q); val c = -2 * cos(w)
            return Biquad(1 + al * a, c, 1 - al * a, 1 + al / a, c, 1 - al / a)
        }
        fun shelf(hz: Double, gain: Double, high: Boolean): Biquad {
            val a = 10.0.pow(gain / 40); val w = 2 * PI * hz / RATE; val s = if (high) -1 else 1; val co = cos(w) * s
            val b = sin(w) * sqrt(a) * sqrt(2.0)
            return Biquad(a * (a + 1 - (a - 1) * co + b), s * 2 * a * (a - 1 - (a + 1) * co), a * (a + 1 - (a - 1) * co - b),
                a + 1 + (a - 1) * co + b, s * -2 * (a - 1 + (a + 1) * co), a + 1 + (a - 1) * co - b)
        }
    }
}

private fun ease(ms: Double) = if (ms < 1e-3) 0.0 else exp(-2 * PI * 1000 / RATE / ms)

private class Compressor(threshold: Double, ratio: Double, attack: Double, release: Double) : Effect {
    private val t = db(threshold); private val p = 1 / ratio - 1; private val up = ease(attack); private val down = ease(release)
    private val env = DoubleArray(2)
    override fun run(x: Array<FloatArray>, at: Int, n: Int) {
        for (c in 0..1) { val d = x[c]; var e = env[c]
            for (i in at until at + n) { val v = abs(d[i]).toDouble(); e = v + (if (v > e) up else down) * (e - v); if (e > t) d[i] = (d[i] * (e / t).pow(p)).toFloat() }
            env[c] = if (e < 1e-20) 0.0 else e }
    }
}

private class Gate(threshold: Double, private val ratio: Double, attack: Double, release: Double) : Effect {
    private val t = db(threshold); private val up = ease(attack); private val down = ease(release); private val fall = ease(50.0)
    private val rms = DoubleArray(2); private val env = DoubleArray(2)
    override fun run(x: Array<FloatArray>, at: Int, n: Int) {
        for (c in 0..1) { val d = x[c]; var r = rms[c]; var e = env[c]
            for (i in at until at + n) {
                val v = d[i].toDouble() * d[i]; r = if (v > r) v else v + fall * (r - v)
                val l = sqrt(r); e = l + (if (l > e) up else down) * (e - l)
                if (e <= t) d[i] = (d[i] * (e / t).pow(ratio - 1)).toFloat()
            }
            rms[c] = max(r, 1e-30); env[c] = max(e, 1e-30) }
    }
}

/** A second voice a moment later, whose delay drifts. */
private class Chorus(rate: Double, depth: Double, centre: Double, private val mix: Float) : Effect {
    private val size = 8192; private val line = Array(2) { FloatArray(size) }
    private var w = 0; private var phase = 0.0
    private val step = 2 * PI * rate / RATE; private val mid = centre / 1000 * RATE; private val swing = depth * 0.5 * 0.02 * RATE
    override fun run(x: Array<FloatArray>, at: Int, n: Int) {
        for (i in at until at + n) {
            val far = max(1.0, mid - swing * sin(phase)); phase += step
            val k = far.toInt(); val f = (far - k).toFloat()
            for (c in 0..1) { val l = line[c]; l[w] = x[c][i]
                val y = l[(w - k + size) and (size - 1)] * (1 - f) + l[(w - k - 1 + size) and (size - 1)] * f
                x[c][i] = x[c][i] * (1 - mix) + y * mix }
            w = (w + 1) and (size - 1)
        }
        if (phase > 2 * PI) phase %= 2 * PI
    }
}

private class Echo(seconds: Double, private val back: Float, private val mix: Float) : Effect {
    private val long = max(1, (seconds * RATE).toInt()); private val line = Array(2) { FloatArray(long) }; private var w = 0
    override fun run(x: Array<FloatArray>, at: Int, n: Int) {
        for (i in at until at + n) {
            for (c in 0..1) { val y = line[c][w]; line[c][w] = x[c][i] + y * back; x[c][i] = x[c][i] * (1 - mix) + y * mix }
            w = (w + 1) % long
        }
    }
}

/** The well-known "Freeverb" room: eight echoes that feed themselves, then four that smear. */
private class Reverb(room: Double, damping: Double, wet: Double, dry: Double) : Effect {
    private val feed = (room * 0.28 + 0.7).toFloat(); private val damp = (damping * 0.4).toFloat()
    private val wet = (wet * 3).toFloat(); private val dry = (dry * 2).toFloat()
    private class Line(size: Int) { val b = FloatArray(size); var i = 0; var last = 0f }
    private fun lines(vararg t: Int) = Array(2) { c -> t.map { Line(((it + 23 * c).toLong() * RATE / 44100).toInt()) } }
    private val combs = lines(1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617); private val smears = lines(556, 441, 341, 225)
    override fun run(x: Array<FloatArray>, at: Int, n: Int) {
        for (i in at until at + n) {
            val v = (x[0][i] + x[1][i]) * 0.015f
            for (c in 0..1) {
                var y = 0f
                for (l in combs[c]) { val o = l.b[l.i]; l.last = o * (1 - damp) + l.last * damp + 1e-20f; l.b[l.i] = v + l.last * feed; if (++l.i == l.b.size) l.i = 0; y += o }
                for (l in smears[c]) { val o = l.b[l.i]; l.b[l.i] = y + o * 0.5f; if (++l.i == l.b.size) l.i = 0; y = o - y }
                x[c][i] = x[c][i] * dry + y * wet
            }
        }
    }
}

/** The effects that can change while the sound plays. */
class Chain(fx: AudioFx) : Effect {
    private val steps: List<Effect> = if (!fx.enabled) emptyList() else buildList {
        if (fx.rumble > 0) repeat(4) { add(Biquad.highpass(25 + 85 * fx.rumble)) }
        if (fx.hum > 0) for (k in 1..6) add(Biquad.peak(fx.hum * k.toDouble(), if (k < 4) -30.0 else -18.0, 14 * sqrt(k.toDouble())))
        if (fx.gate > 0) add(Gate(-70 + 45 * fx.gate, 6.0, 2.0, 180.0))
        if (fx.highpass > 20) add(Biquad.highpass(fx.highpass))
        if (fx.bass != 0.0) add(Biquad.shelf(120.0, fx.bass, false))
        if (fx.warmth != 0.0) add(Biquad.peak(250.0, fx.warmth, 0.8))
        if (fx.presence != 0.0) add(Biquad.peak(3000.0, fx.presence, 0.9))
        if (fx.treble != 0.0) add(Biquad.shelf(8000.0, fx.treble, true))
        if (fx.air != 0.0) add(Biquad.shelf(12000.0, fx.air, true))
        if (fx.drive > 0) { add(Drive(db(24 * fx.drive).toFloat())); add(Gain(db(-13 * fx.drive).toFloat())) }
        if (fx.compOn) { add(Compressor(fx.compThreshold, fx.compRatio, fx.compAttack, fx.compRelease)); if (fx.compMakeup != 0.0) add(Gain(db(fx.compMakeup).toFloat())) }
        if (fx.double > 0) add(Chorus(0.7, 0.12, 17.0, (0.5 * fx.double).toFloat()))
        if (fx.echo > 0) add(Echo(fx.echoTime, fx.echoFeedback.toFloat(), fx.echo.toFloat()))
        if (fx.reverb > 0) add(Reverb(fx.reverbSize, fx.reverbDamping, fx.reverb, 1 - fx.reverb * 0.5))
        if (fx.gain != 0.0) add(Gain(db(fx.gain).toFloat()))
        if (fx.limiter && isNotEmpty()) add(limiter())
    }
    val idle get() = steps.isEmpty()
    override fun run(x: Array<FloatArray>, at: Int, n: Int) { for (s in steps) s.run(x, at, n) }

    companion object { fun limiter(ceiling: Double = -1.0): Effect = Compressor(ceiling, 60.0, 0.05, 100.0) }
}
