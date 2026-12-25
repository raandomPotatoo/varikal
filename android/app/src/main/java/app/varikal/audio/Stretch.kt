package app.varikal.audio

import java.io.File
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Makes sound faster, slower, higher or lower, each without the other.
 *
 * A phase vocoder: the sound is taken apart into pitches 47 times a second and put together again at another
 * pace. Every pitch around a peak turns together with the peak, and both sides turn alike, which keeps voices
 * from sounding far away. Where a drum or a consonant begins, everything starts afresh so that it stays sharp.
 */
object Stretch {
    private const val N = 4096
    private const val HOP = 1024
    private const val BINS = N / 2 + 1
    private val WINDOW = FloatArray(N) { sqrt(0.5 - 0.5 * cos(2 * PI * it / N)).toFloat() * sqrt(2 / 4.0).toFloat() }

    /** [speed] 2 is twice as fast; [semitones] moves the notes. */
    fun run(src: Pcm, out: File, speed: Double, semitones: Double, step: (Double) -> Unit = {}): FilePcm {
        val up = 2.0.pow(semitones / 12)
        val target = (src.frames / speed).roundToInt()
        PcmWriter(out, true).use { w ->
            // Stretched by as much as the notes go up, then played that much faster.
            val pitch = Resampler(w, up, target)
            if (abs(speed / up - 1) < 1e-6) src.blocks(8192, step) { b, _, n -> pitch.write(b, n) } else vocoder(src, speed / up, (target * up).toInt() + N, pitch, step)
            pitch.end()
            return w.finish()
        }
    }

    private fun vocoder(src: Pcm, speed: Double, length: Int, to: Resampler, step: (Double) -> Unit) {
        val fft = Fft(N)
        val x = Array(2) { FloatArray(N) }; val y = FloatArray(N)
        val re = Array(2) { FloatArray(BINS) }; val im = Array(2) { FloatArray(BINS) }
        val pre = Array(2) { FloatArray(BINS) }; val pim = Array(2) { FloatArray(BINS) }
        val mag = FloatArray(BINS); val last = FloatArray(BINS)
        // How far each pitch has been turned so far, as a point on the circle.
        var tr = FloatArray(BINS) { 1f }; var ti = FloatArray(BINS)
        var nr = FloatArray(BINS); var ni = FloatArray(BINS)
        val sum = Array(2) { FloatArray(N) }
        val peaks = IntArray(BINS); val ahead = DoubleArray(BINS) { 2 * PI * it * HOP / N }
        val hopIn = HOP * speed
        val frames = (length + N) / HOP
        var calm = 0
        for (k in 0 until frames) {
            val at = (k * hopIn - N / 2.0 * 1).roundToInt()
            fun look(from: Int, r: Array<FloatArray>, i: Array<FloatArray>) {
                src.read(from, x, 0, N)
                for (c in 0..1) { for (j in 0 until N) x[c][j] *= WINDOW[j]; fft.forward(x[c], r[c], i[c]) }
            }
            look(at, re, im)
            var rise = 0f; var all = 1e-9f
            for (b in 0 until BINS) {
                val m = sqrt(re[0][b] * re[0][b] + im[0][b] * im[0][b] + re[1][b] * re[1][b] + im[1][b] * im[1][b])
                if (b > 40) { rise += max(0f, m - last[b]); all += m }
                mag[b] = m; last[b] = m
            }
            val sudden = k == 0 || (rise / all > 0.62f && calm > 3)
            calm = if (sudden) 0 else calm + 1
            if (sudden && k > 0) { // start afresh above the lowest notes, which would click
                for (b in 6 until BINS) { tr[b] = 1f; ti[b] = 0f }
            }
            if (k > 0) {
                look(at - HOP, pre, pim)            // one hop earlier in the original: how far each pitch turns by itself
                var n = 0
                for (b in 2 until BINS - 2) if (mag[b] > mag[b - 1] && mag[b] >= mag[b + 1] && mag[b] > mag[b - 2] && mag[b] >= mag[b + 2]) peaks[n++] = b
                if (n == 0) peaks[n++] = 1
                val back = (k * hopIn - N / 2.0).roundToInt() - ((k - 1) * hopIn - N / 2.0).roundToInt()
                for (p in 0 until n) {
                    val b = peaks[p]
                    val lo = if (p == 0) 0 else valley(mag, peaks[p - 1], b); val hi = if (p == n - 1) BINS else valley(mag, b, peaks[p + 1])
                    // The turn in one output hop, from the sum of both sides so that they stay together.
                    var cr = 0f; var ci = 0f
                    for (c in 0..1) { cr += re[c][b] * pre[c][b] + im[c][b] * pim[c][b]; ci += im[c][b] * pre[c][b] - re[c][b] * pim[c][b] }
                    val turnOut = ahead[b] + wrap(kotlin.math.atan2(ci, cr).toDouble() - ahead[b])
                    val extra = turnOut * (1 - back.toDouble() / HOP)           // what the original did not turn between the windows used
                    val a = cos(extra).toFloat(); val s = sin(extra).toFloat()
                    val r0 = if (sudden && b >= 6) 1f else tr[b]; val i0 = if (sudden && b >= 6) 0f else ti[b]
                    val r = if (sudden && b >= 6) 1f else r0 * a - i0 * s; val i = if (sudden && b >= 6) 0f else r0 * s + i0 * a
                    val f = 1 / sqrt(r * r + i * i + 1e-20f)
                    for (q in lo until hi) { nr[q] = r * f; ni[q] = i * f }
                }
                var t = tr; tr = nr; nr = t; t = ti; ti = ni; ni = t
            }
            for (c in 0..1) {
                val r = re[c]; val i = im[c]
                for (b in 0 until BINS) { val a = r[b] * tr[b] - i[b] * ti[b]; i[b] = r[b] * ti[b] + i[b] * tr[b]; r[b] = a }
                i[0] = 0f; i[BINS - 1] = 0f
                fft.inverse(r, i, y)
                for (j in 0 until N) sum[c][j] += y[j] * WINDOW[j]
            }
            // The first half window lies before the sound begins.
            if (k * HOP >= N / 2) to.write(sum, HOP)
            for (c in 0..1) { System.arraycopy(sum[c], HOP, sum[c], 0, N - HOP); sum[c].fill(0f, N - HOP, N) }
            if (k % 50 == 0) step(k.toDouble() / frames)
        }
    }

    private fun wrap(x: Double) = x - 2 * PI * Math.rint(x / (2 * PI))
    private fun valley(m: FloatArray, a: Int, b: Int): Int { var k = a + 1; for (i in a + 1..b) if (m[i] < m[k]) k = i; return k }

    /** Reads sound at another pace, and cuts or pads it to exactly [target] frames. */
    private class Resampler(val out: PcmWriter, val pace: Double, val target: Int) {
        private val half = (16 * max(1.0, pace)).toInt(); private val steps = 256
        private val taps = if (abs(pace - 1) < 1e-9) null else Array(steps + 1) { p -> FloatArray(2 * half) { k ->
            val x = k - half + 1 - p / steps.toDouble(); val cut = min(1.0, 1 / pace) * 0.96
            val w = if (abs(x) >= half) 0.0 else 0.5 + 0.5 * cos(PI * x / half)
            (if (abs(x) < 1e-9) cut else sin(PI * cut * x) / (PI * x) * w).toFloat() } }
        private var buf = Array(2) { FloatArray(1 shl 15) }
        private var have = half; private var base = -half.toLong(); private var made = 0L
        private val o = Array(2) { FloatArray(1 shl 14) }

        fun write(x: Array<FloatArray>, n: Int) {
            if (taps == null) { val k = min(n, target - out.frames); if (k > 0) out.write(x, 0, k); return }
            if (have + n > buf[0].size) buf = Array(2) { buf[it].copyOf(2 * (have + n)) }
            for (c in 0..1) System.arraycopy(x[c], 0, buf[c], have, n)
            have += n
            var i = 0
            while (true) {
                val pos = made * pace; val k = pos.toLong(); val f = (pos - k) * steps; val p = f.toInt(); val g = (f - p).toFloat()
                val s = (k - half + 1 - base).toInt()
                if (s + 2 * half > have) break
                val a = taps[p]; val b = taps[p + 1]
                for (c in 0..1) { val d = buf[c]; var v = 0f; var u = 0f; for (t in a.indices) { v += a[t] * d[s + t]; u += b[t] * d[s + t] }; o[c][i] = v + (u - v) * g }
                made++
                if (++i == o[0].size) { put(i); i = 0 }
            }
            put(i)
            val drop = ((made * pace).toLong() - half + 1 - base).toInt().coerceIn(0, have)
            for (c in 0..1) System.arraycopy(buf[c], drop, buf[c], 0, have - drop)
            have -= drop; base += drop
        }
        private fun put(n: Int) { val k = min(n, target - out.frames); if (k > 0) out.write(o, 0, k) }
        fun end() { val quiet = Array(2) { FloatArray(4096) }; if (taps != null) write(quiet, 4096); while (out.frames < target) out.write(quiet, 0, min(4096, target - out.frames)) }
    }
}
