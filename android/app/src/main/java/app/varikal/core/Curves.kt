package app.varikal.core

import kotlin.math.pow
import kotlin.math.tanh

/** Turns the colour sliders into one curve for each colour, as the PC program does. */
object Curves {
    /** A smooth curve through the points that never overshoots them. */
    fun spline(points: List<List<Double>>, x: Double): Double {
        val p = points.sortedBy { it[0] }
        val n = p.size
        if (n == 2 || x <= p[0][0] || x >= p[n - 1][0]) {
            if (x <= p[0][0]) return p[0][1]
            if (x >= p[n - 1][0]) return p[n - 1][1]
            return p[0][1] + (x - p[0][0]) / (p[1][0] - p[0][0]) * (p[1][1] - p[0][1])
        }
        val h = DoubleArray(n - 1) { p[it + 1][0] - p[it][0] }
        val d = DoubleArray(n - 1) { (p[it + 1][1] - p[it][1]) / h[it] }
        fun m(i: Int) = when (i) {
            0 -> d[0]
            n - 1 -> d[n - 2]
            else -> if (d[i - 1] * d[i] > 0) 2 * d[i - 1] * d[i] / (d[i - 1] + d[i] + 1e-12) else 0.0
        }
        var i = 0
        while (i < n - 2 && x > p[i + 1][0]) i++
        val t = ((x - p[i][0]) / h[i]).coerceIn(0.0, 1.0)
        return (1 + 2 * t) * (1 - t).pow(2) * p[i][1] + t * (1 - t).pow(2) * h[i] * m(i) + t * t * (3 - 2 * t) * p[i + 1][1] + t * t * (t - 1) * h[i] * m(i + 1)
    }

    /** Output level for [n] input levels, for red, green and blue. */
    fun channels(g: Grade, n: Int = 256): Array<DoubleArray> {
        val warm = g.warmth / 100 * 0.22; val tint = g.tint / 100 * 0.16
        return listOf("r" to 1 + warm + tint / 2, "g" to 1 - tint, "b" to 1 - warm + tint / 2).map { (name, gain) ->
            DoubleArray(n) { k ->
                var y = k / (n - 1.0) * gain * 2.0.pow(g.brightness / 100 * 1.2)
                if ((gain * g.brightness > 0 || gain > 1) && y > 0.8) y = 0.8 + 0.2 * tanh((y - 0.8) / 0.2)
                y = y.coerceIn(0.0, 1.0)
                y += g.shadows / 100 * 0.45 * y * (1 - y).pow(3) * 2.4 + g.highlights / 100 * 0.45 * y.pow(3) * (1 - y) * 2.4
                val c = g.contrast / 100
                if (c > 0) y = (1 - c) * y + c * (y * y * (3 - 2 * y)) else if (c < 0) y = 0.5 + (y - 0.5) * (1 + c * 0.7)
                y = spline(g.curve("rgb"), y.coerceIn(0.0, 1.0))
                spline(g.curve(name), y.coerceIn(0.0, 1.0)).coerceIn(0.0, 1.0)
            }
        }.toTypedArray()
    }
}
