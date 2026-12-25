package app.varikal.audio

import kotlin.math.abs
import kotlin.math.ln
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt

/** How loud a sound is to the ear, and how far apart two recordings of one performance are. */
object Measure {
    const val YOUTUBE = -14.0       // YouTube turns louder uploads down to about this

    /** Loudness in LUFS (EBU R128), or null for silence. */
    fun loudness(src: Pcm, chain: Effect? = null): Double? {
        val shelf = Biquad(1.53512485958697, -2.69169618940638, 1.19839281085285, 1.0, -1.69065929318241, 0.73248077421585)
        val low = Biquad(1.0, -2.0, 1.0, 1.0, -1.99004745483398, 0.99007225036621)
        val hop = RATE / 10; val parts = mutableListOf<Double>()
        src.blocks(hop) { b, _, n ->
            chain?.run(b, 0, n); shelf.run(b, 0, n); low.run(b, 0, n)
            var s = 0.0; for (c in b) for (i in 0 until n) s += c[i].toDouble() * c[i]
            if (n == hop) parts += s / n
        }
        val blocks = (0..parts.size - 4).map { k -> (parts[k] + parts[k + 1] + parts[k + 2] + parts[k + 3]) / 4 }
        fun lufs(x: Double) = -0.691 + 10 * log10(x + 1e-30)
        val loud = blocks.filter { lufs(it) > -70 }
        if (loud.isEmpty()) return null
        val gate = lufs(loud.average()) - 10
        return lufs(loud.filter { lufs(it) > gate }.average()).takeIf { it > -69 }
    }

    private fun strikes(x: FloatArray, step: Int): FloatArray {
        val n = x.size / step
        if (n < 2) return FloatArray(2)
        val level = DoubleArray(n) { k -> var s = 0.0; for (i in k * step until (k + 1) * step) s += x[i].toDouble() * x[i]; ln(1 + 200 * sqrt(s / step)) }
        val rise = FloatArray(n) { if (it == 0) 0f else max(0.0, level[it] - level[it - 1]).toFloat() }
        val mean = rise.average().toFloat()
        return FloatArray(n) { rise[it] - mean }
    }

    /** How alike two sounds are at every distance: index k is b moved k later, counted round from the end for earlier. */
    private fun compare(a: FloatArray, b: FloatArray, n: Int): FloatArray {
        val f = Fft(n); val h = n / 2 + 1
        val ar = FloatArray(h); val ai = FloatArray(h); val br = FloatArray(h); val bi = FloatArray(h)
        f.forward(a.copyOf(n), ar, ai); f.forward(b.copyOf(n), br, bi)
        for (i in 0 until h) { val r = ar[i] * br[i] + ai[i] * bi[i]; ai[i] = ai[i] * br[i] - ar[i] * bi[i]; ar[i] = r }
        return FloatArray(n).also { f.inverse(ar, ai, it) }
    }

    private fun norm(x: FloatArray): Double { var s = 0.0; for (v in x) s += v.toDouble() * v; return sqrt(s) }
    private fun above(n: Int): Int { var p = 1; while (p <= n) p *= 2; return p }

    /** Seconds to add to [other] so that it lines up with [reference], and how sure that is, 0..1. */
    fun offset(reference: FloatArray, other: FloatArray, rate: Int = 16_000): Pair<Double, Double> {
        val step = rate / 100
        val a = strikes(reference, step); val b = strikes(other, step)
        val n = above(a.size + b.size); val c = compare(a, b, n)
        var lag = 0; var top = -1f
        for (k in -b.size + 1 until a.size) { val v = c[(k + n) % n]; if (v > top) { top = v; lag = k } }
        val sure = top / (norm(a) * norm(b) + 1e-9)
        // Ten seconds that both share are enough for the fine step.
        val lo = max(0, lag * step); val hi = min(reference.size, lag * step + other.size)
        val mid = (lo + hi) / 2; val half = min((hi - lo) / 2, 5 * rate)
        val from = max(0, mid - half); val m = min(2 * half, min(reference.size - from, other.size - (from - lag * step)))
        if (m > rate) {
            fun part(x: FloatArray, at: Int): FloatArray { val p = x.copyOfRange(at, at + m); val mean = p.average().toFloat(); for (i in p.indices) p[i] -= mean; return p }
            val x = part(reference, from); val y = part(other, from - lag * step)
            val w = above(2 * m); val fine = compare(x, y, w); val reach = 2 * step
            var best = 0; var high = -1f
            for (k in -reach..reach) { val v = fine[(k + w) % w]; if (v > high) { high = v; best = k } }
            if (high / (norm(x) * norm(y) + 1e-9) > 0.2) return (lag * step + best).toDouble() / rate to max(sure, 0.9)
        }
        return lag * step / rate.toDouble() to sure
    }
}
