package app.varikal.audio

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/** The strength of each pitch in a short stretch of sound, and back again. [n] is a power of two. */
class Fft(val n: Int) {
    private val h = n / 2
    private val c = FloatArray(h); private val s = FloatArray(h)            // turns for the half-size transform and the last step
    private val flip = IntArray(h)
    private val bits = Integer.numberOfTrailingZeros(h)

    init {
        for (i in 0 until h) { c[i] = cos(2 * PI * i / n).toFloat(); s[i] = sin(2 * PI * i / n).toFloat(); flip[i] = if (bits == 0) 0 else Integer.reverse(i) ushr (32 - bits) }
    }

    private fun turn(re: FloatArray, im: FloatArray, back: Boolean) {
        for (i in 0 until h) { val j = flip[i]; if (j > i) { var t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t } }
        val sign = if (back) 1f else -1f
        var len = 2
        while (len <= h) {
            val half = len / 2; val step = n / len
            var i = 0
            while (i < h) {
                var k = 0
                for (j in i until i + half) {
                    val wr = c[k]; val wi = sign * s[k]
                    val xr = re[j + half] * wr - im[j + half] * wi; val xi = re[j + half] * wi + im[j + half] * wr
                    re[j + half] = re[j] - xr; im[j + half] = im[j] - xi
                    re[j] += xr; im[j] += xi
                    k += step
                }
                i += len
            }
            len *= 2
        }
    }

    /** [x] has n samples; [re] and [im] get n/2+1 values. */
    fun forward(x: FloatArray, re: FloatArray, im: FloatArray) {
        for (i in 0 until h) { re[i] = x[2 * i]; im[i] = x[2 * i + 1] }
        turn(re, im, false)
        val r0 = re[0]; val i0 = im[0]
        re[0] = r0 + i0; im[0] = 0f; re[h] = r0 - i0; im[h] = 0f
        var k = 1
        while (k <= h / 2) {
            val j = h - k
            val er = (re[k] + re[j]) / 2; val ei = (im[k] - im[j]) / 2
            val or = (im[k] + im[j]) / 2; val oi = (re[j] - re[k]) / 2
            val tr = or * c[k] + oi * s[k]; val ti = oi * c[k] - or * s[k]
            re[k] = er + tr; im[k] = ei + ti; re[j] = er - tr; im[j] = ti - ei
            k++
        }
    }

    /** The way back. [re] and [im] are used up. */
    fun inverse(re: FloatArray, im: FloatArray, x: FloatArray) {
        val a = re[0]; val b = re[h]
        re[0] = (a + b) / 2; im[0] = (a - b) / 2
        var k = 1
        while (k <= h / 2) {
            val j = h - k
            val er = (re[k] + re[j]) / 2; val ei = (im[k] - im[j]) / 2
            val tr = (re[k] - re[j]) / 2; val ti = (im[k] + im[j]) / 2
            val or = tr * c[k] - ti * s[k]; val oi = ti * c[k] + tr * s[k]
            re[k] = er - oi; im[k] = ei + or; re[j] = er + oi; im[j] = or - ei
            k++
        }
        turn(re, im, true)
        for (i in 0 until h) { x[2 * i] = re[i] / h; x[2 * i + 1] = im[i] / h }
    }
}
