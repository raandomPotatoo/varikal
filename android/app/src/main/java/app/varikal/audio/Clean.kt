package app.varikal.audio

import java.io.File
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.PI
import kotlin.math.pow
import kotlin.math.sqrt

/** Takes noise, clicks, bursts of breath and sharp s sounds out of a recording. Works through files in blocks. */
object Clean {
    private const val N = 2048
    private const val HOP = 512
    private const val BINS = N / 2 + 1
    private val WINDOW = FloatArray(N) { sqrt(0.5 - 0.5 * cos(2 * PI * it / N)).toFloat() }

    private fun percentile(x: DoubleArray, share: Double): Double {
        x.sort(); val p = share * (x.size - 1); val k = p.toInt()
        return x[k] + (p - k) * (x[min(k + 1, x.size - 1)] - x[k])
    }

    private class Look(val src: Pcm) {
        val fft = Fft(N); val x = Array(2) { FloatArray(N) }; val re = Array(2) { FloatArray(BINS) }; val im = Array(2) { FloatArray(BINS) }
        /** The spectrum of window [k]; the sound begins one window in. */
        fun at(k: Int, power: FloatArray) {
            src.read(k * HOP - N, x, 0, N)
            for (c in 0..1) { for (i in 0 until N) x[c][i] *= WINDOW[i]; fft.forward(x[c], re[c], im[c]) }
            for (b in 0 until BINS) power[b] = (re[0][b] * re[0][b] + im[0][b] * im[0][b] + re[1][b] * re[1][b] + im[1][b] * im[1][b]) / 2
        }
    }

    /** How loud each pitch is in the quietest moments. */
    private fun floor(look: Look, frames: Int): FloatArray {
        val quiet = mutableListOf<FloatArray>(); val p = FloatArray(BINS)
        val last = max(0, frames - 8)
        for (at in (0 until 700).map { (it * last / 699.0).toInt() }.distinct()) {
            val sum = FloatArray(BINS); val n = min(8, frames - at)
            for (k in at until at + n) { look.at(k, p); for (b in p.indices) sum[b] += p[b] / n }
            if (sum.sum() > 1e-6) quiet += sum
        }
        if (quiet.isEmpty()) return FloatArray(BINS)
        return FloatArray(BINS) { b -> (percentile(DoubleArray(quiet.size) { quiet[it][b].toDouble() }, 0.1) * 1.3).toFloat() }
    }

    /** A running average of [n] neighbours. */
    private fun smooth(x: FloatArray, n: Int): FloatArray {
        val r = n / 2; val out = FloatArray(x.size)
        for (i in x.indices) { var s = 0f; for (k in i - r..i + r) s += x[k.coerceIn(0, x.size - 1)]; out[i] = s / n }
        return out
    }

    fun clean(src: Pcm, out: File, denoise: Double, deess: Double, pops: Double, step: (Double) -> Unit = {}): FilePcm {
        val look = Look(src); val frames = (src.frames + 2 * N) / HOP + 1
        val noise = if (denoise > 0) floor(look, frames) else null
        fun bins(lo: Double, hi: Double) = (0 until BINS).filter { val hz = it * RATE.toDouble() / N; hz in lo..hi }.let { it.first()..it.last() }
        val sharp = bins(5000.0, 11000.0); val body = bins(300.0, 4000.0); val deep = bins(1.0, 110.0)
        fun FloatArray.over(r: IntRange): Double { var s = 0.0; for (b in r) s += this[b]; return s }

        // What needs to look ahead is one number for each window, so a first pass collects those.
        val less = FloatArray(frames); val calm = FloatArray(frames)
        if (deess > 0 || pops > 0) {
            val p = FloatArray(BINS); val low = DoubleArray(frames); val mid = DoubleArray(frames); val high = DoubleArray(frames)
            for (k in 0 until frames) { look.at(k, p); low[k] = p.over(deep); mid[k] = p.over(body); high[k] = p.over(sharp); if (k % 200 == 0) step(0.4 * k / frames) }
            if (deess > 0) smooth(FloatArray(frames) { (((10 * log10((high[it] + 1e-9) / (mid[it] + 1e-9)) + 4) * 1.2).coerceIn(0.0, 16.0) * deess).toFloat() }, 3).copyInto(less)
            if (pops > 0) smooth(FloatArray(frames) { k ->
                val near = DoubleArray(91) { low[(k - 45 + it).coerceIn(0, frames - 1)] }
                val usual = max(percentile(near, 0.5), mid[k] * 0.1)
                ((10 * log10((low[k] + 1e-9) / (usual + 1e-9)) - (14 - 8 * pops)) * 1.5).coerceIn(0.0, 30.0).toFloat()
            }, 3).copyInto(calm)
        }

        val least = 10.0.pow(-(6 + 24 * denoise) / 20).toFloat(); val hard = (1.2 + 3 * denoise).toFloat()
        val p = FloatArray(BINS)
        fun power5(k: Int): FloatArray = FloatArray(BINS).also { look.at(k.coerceIn(0, frames - 1), it) }
        val powers = ArrayDeque<FloatArray>()           // windows k-4 .. k+4
        val keeps = ArrayDeque<FloatArray>()            // windows k-1 .. k+1
        fun keepOf(k: Int): FloatArray {                // from the average of five windows around k
            val g = FloatArray(BINS)
            for (b in 0 until BINS) { var s = 0f; for (j in -2..2) s += powers[k + j][b]; g[b] = sqrt((1 - hard * noise!![b] / max(s / 5, 1e-12f)).coerceIn(0f, 1f)) }
            return g
        }
        if (noise != null) { for (j in -3..3) powers += power5(j); for (j in 2..4) keeps += keepOf(j) }

        val sum = Array(2) { FloatArray(N) }; val y = FloatArray(N); val g = FloatArray(BINS)
        PcmWriter(out, true).use { w ->
            var left = src.frames
            for (k in 0 until frames) {
                if (noise != null) {
                    if (k > 0) { powers.removeFirst(); powers += power5(k + 3); keeps.removeFirst(); keeps += keepOf(4) }
                    val t = FloatArray(BINS) { (keeps[0][it] + keeps[1][it] + keeps[2][it]) / 3 }
                    smooth(t, 5).copyInto(g); for (b in g.indices) g[b] = max(g[b], least)
                } else g.fill(1f)
                if (deess > 0) { val d = db(-less[k].toDouble()).toFloat(); for (b in sharp) g[b] *= d }
                if (pops > 0) { val d = db(-calm[k].toDouble()).toFloat(); for (b in deep) g[b] *= d; g[0] *= d }
                look.at(k, p)
                for (c in 0..1) {
                    val re = look.re[c]; val im = look.im[c]
                    for (b in g.indices) { re[b] *= g[b]; im[b] *= g[b] }
                    look.fft.inverse(re, im, y)
                    for (i in 0 until N) sum[c][i] += y[i] * WINDOW[i] / 2
                }
                if (k * HOP >= N && left > 0) { val n = min(HOP, left); w.write(sum, 0, n); left -= n }
                for (c in 0..1) { System.arraycopy(sum[c], HOP, sum[c], 0, N - HOP); sum[c].fill(0f, N - HOP, N) }
                if (k % 200 == 0) step(0.4 + 0.6 * k / frames)
            }
            return w.finish()
        }
    }

    // --- clicks
    private const val ROOM = 1600       // samples on each side of a click that are looked at to repair it

    /** Draws a smooth line over jumps of a few thousandths of a second that stand out from both sides. */
    fun declick(src: Pcm, out: File, amount: Double, step: (Double) -> Unit = {}): FilePcm {
        val ms = RATE / 1000; val over = 26 - 18 * amount; val blocks = src.frames / ms
        val fixes = List(2) { mutableListOf<Pair<Int, Int>>() }
        PcmWriter(out, true).use { w ->
            if (blocks < 40) { src.blocks { b, _, n -> w.write(b, 0, n) }; return w.finish() }
            val peak = Array(2) { FloatArray(blocks) }
            val past = Array(2) { FloatArray(3) }
            fun rough(b: FloatArray, m: FloatArray, i: Int): Float {
                fun v(j: Int) = if (j >= 0) b[j] else m[3 + j]
                return abs(v(i) - 3 * v(i - 1) + 3 * v(i - 2) - v(i - 3))
            }
            src.blocks(ms * 100, { step(0.5 * it) }) { b, at, n ->
                for (c in 0..1) { for (i in 0 until n) { val k = (at + i) / ms; if (k < blocks) peak[c][k] = max(peak[c][k], rough(b[c], past[c], i)) }
                    if (n >= 3) for (j in 0..2) past[c][j] = b[c][n - 3 + j] }
            }
            for (c in 0..1) {
                val pk = peak[c]; fun at(k: Int) = pk[k.coerceIn(0, blocks - 1)].toDouble()
                val before = DoubleArray(blocks) { k -> percentile(DoubleArray(12) { at(k - 16 + it) }, 0.5) }
                val after = DoubleArray(blocks) { k -> percentile(DoubleArray(12) { at(k + 4 + it) }, 0.7) }
                var k = 0
                while (k < blocks) {
                    if (pk[k] <= over * max(max(before[k], after[k]), 2e-5)) { k++; continue }
                    val a = k; while (k < blocks && pk[k] > over * max(max(before[k], after[k]), 2e-5)) k++
                    if (k - a > 6) continue
                    val usual = 5 * max(max(before[a], after[k - 1]), 4e-6)
                    val buf = src.all(a * ms - 3, (k - a) * ms + 3)[c]
                    val where = (0 until (k - a) * ms).filter { abs(buf[it + 3] - 3 * buf[it + 2] + 3 * buf[it + 1] - buf[it]) > usual }
                    if (where.isEmpty()) continue
                    val lo = a * ms + where.first() - 6; val hi = a * ms + where.last() + ms
                    if (lo >= ROOM && hi <= src.frames - ROOM) fixes[c] += lo to hi
                }
            }
            // The repairs are few, so they are worked out first and laid in as the sound is copied.
            val laid = List(2) { c -> mutableListOf<Pair<Int, FloatArray>>().also { done ->
                for ((lo, hi) in fixes[c]) {
                    val x = src.all(lo - ROOM, hi - lo + 2 * ROOM)[c]
                    for ((s, d) in done.takeLast(4)) for (i in d.indices) { val p = s + i - (lo - ROOM); if (p in x.indices) x[p] = d[i] }
                    done += lo to fill(DoubleArray(x.size) { x[it].toDouble() }, ROOM, ROOM + hi - lo)
                } } }
            src.blocks(8192, { step(0.5 + 0.5 * it) }) { b, at, n ->
                for (c in 0..1) for ((lo, d) in laid[c]) for (p in max(lo, at) until min(lo + d.size, at + n)) b[c][p - at] = d[p - lo]
                w.write(b, 0, n)
            }
            return w.finish()
        }
    }

    /** What most likely belongs in x[a, b). A voice repeats itself, so the nearest stretch that fits is borrowed. */
    private fun fill(x: DoubleArray, a: Int, b: Int): FloatArray {
        val near = 250; val lo = a - near; val hi = b + near; val m = hi - lo
        fun kept(i: Int) = i < near || i >= near + b - a
        var own = 0.0; for (i in 0 until m) if (kept(i)) own += x[lo + i] * x[lo + i]
        var best = 0.0; var at = -1; var scale = 0.0
        for (s in 0..x.size - m) {
            if (!(s + near + b - a <= a || s + near >= b)) continue
            var fit = 0.0; var pow = 0.0
            for (i in 0 until near) { val v = x[s + i]; fit += v * x[lo + i]; pow += v * v }
            for (i in near + b - a until m) { val v = x[s + i]; fit += v * x[lo + i]; pow += v * v }
            val like = fit / sqrt(pow * own + 1e-20)
            if (like > best) { best = like; at = s; scale = fit / (pow + 1e-12) }
        }
        val copy = DoubleArray(m) { if (at >= 0 && best > 0.5) x[at + it] * scale else 0.0 }
        val more = predict(DoubleArray(m) { x[lo + it] - copy[it] }, near, near + b - a)
        return FloatArray(b - a) { (copy[near + it] + more[it]).toFloat() }
    }

    /** The smoothest continuation through x[a, b), given how each sample follows from the ones before it. */
    private fun predict(x: DoubleArray, a: Int, b: Int, order: Int = 40): DoubleArray {
        val r = DoubleArray(order + 1)
        for ((from, to) in listOf(0 to a, b to x.size)) {
            val n = to - from; val s = DoubleArray(n) { x[from + it] * (0.5 - 0.5 * cos(2 * PI * it / (n - 1))) }
            for (k in 0..order) for (i in 0 until n - k) r[k] += s[i] * s[i + k]
        }
        r[0] = r[0] * (1 + 1e-4) + 1e-9
        val c = solve(Array(order) { i -> DoubleArray(order) { r[abs(i - it)] } }, DoubleArray(order) { r[it + 1] })
        val steps = DoubleArray(order + 1) { if (it == 0) 1.0 else -c[it - 1] }
        // Choose the missing samples so that the surprise in every step that touches them is as small as possible.
        val n = b - a
        val known = x.copyOf().also { it.fill(0.0, a, b) }
        val want = DoubleArray(n + order) { row -> var s = 0.0; for (k in 0..order) { val i = a + row - k; if (i in known.indices) s += steps[k] * known[i] }; -s }
        val same = DoubleArray(order + 1) { d -> var s = 0.0; for (k in 0..order - d) s += steps[k] * steps[k + d]; s }
        return solve(Array(n) { i -> DoubleArray(n) { j -> val d = abs(i - j); if (d <= order) same[d] else 0.0 } }, DoubleArray(n) { j -> var s = 0.0; for (k in 0..order) s += steps[k] * want[j + k]; s })
    }

    /** Solves m·x = v for a matrix that is the same on both sides of its middle line. */
    private fun solve(m: Array<DoubleArray>, v: DoubleArray): DoubleArray {
        val n = v.size
        for (j in 0 until n) {
            for (k in max(0, j - 400) until j) { val f = m[j][k]; if (f != 0.0) for (i in j until n) m[i][j] -= m[i][k] * f }
            val d = sqrt(max(m[j][j], 1e-18)); for (i in j until n) m[i][j] /= d
        }
        val y = v.copyOf()
        for (i in 0 until n) { for (k in 0 until i) y[i] -= m[i][k] * y[k]; y[i] /= m[i][i] }
        for (i in n - 1 downTo 0) { for (k in i + 1 until n) y[i] -= m[k][i] * y[k]; y[i] /= m[i][i] }
        return y
    }
}
