package app.varikal.speech

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import app.varikal.audio.Pcm
import app.varikal.audio.PcmWriter
import app.varikal.audio.RATE
import java.io.File
import java.nio.FloatBuffer
import kotlin.math.max
import kotlin.math.min

/** Splits a song into the singer and the music, eight seconds at a time. */
object Separate {
    const val N = 343_980               // samples the model takes at once
    const val PACE = 44_100
    private const val OVER = N / 4

    /** Gives the singer's part of a stretch of N samples. */
    fun interface Lift { fun voice(x: Array<FloatArray>): Array<FloatArray> }

    class Demucs(model: File) : Lift, AutoCloseable {
        private val env = OrtEnvironment.getEnvironment()
        // The optimiser would unfold this file into 6 GB of tables, and no phone survives that. As it is, it needs about 1 GB and gives the same sound.
        private val session = env.createSession(model.path, OrtSession.SessionOptions().apply { addConfigEntry("mlas.disable_kleidiai", "1"); setIntraOpNumThreads(max(2, min(4, Runtime.getRuntime().availableProcessors() / 2)))
            setMemoryPatternOptimization(false); setCPUArenaAllocator(false); setOptimizationLevel(OrtSession.SessionOptions.OptLevel.NO_OPT) })
        override fun voice(x: Array<FloatArray>): Array<FloatArray> {
            val b = FloatBuffer.allocate(2 * N); b.put(x[0]).put(x[1]); b.flip()
            OnnxTensor.createTensor(env, b, longArrayOf(1, 2, N.toLong())).use { t -> session.run(mapOf("mix" to t), setOf("stems")).use { r ->
                val o = (r[0] as OnnxTensor).floatBuffer       // drums, bass, everything else, singer
                return Array(2) { c -> FloatArray(N).also { o.position((3 * 2 + c) * N); o.get(it) } }
            } }
        }
        override fun close() = session.close()
    }

    /** Writes the singer and the music to two files that together are exactly the song. */
    fun run(song: Pcm, lift: Lift, singer: File, music: File, stop: () -> Boolean = { false }, step: (Double) -> Unit = {}) {
        val hop = N - OVER; val total = (song.frames.toLong() * PACE / RATE).toInt(); val parts = max(1, (total - OVER + hop - 1) / hop)
        var tail = Array(2) { FloatArray(OVER) }
        val back = Back(song.frames)
        PcmWriter(singer, false).use { v -> PcmWriter(music, false).use { m ->
            fun put(x: Array<FloatArray>, n: Int) { val y = back.write(x, n); if (y[0].isNotEmpty()) {
                val s = song.all(v.frames, y[0].size); v.write(y); for (c in 0..1) for (i in y[c].indices) s[c][i] -= y[c][i]; m.write(s) } }
            step(0.0)
            for (k in 0 until parts) {
                if (stop()) throw InterruptedException()
                val x = down(song, k.toLong() * hop, N)
                val y = lift.voice(x)
                if (k > 0) for (c in 0..1) for (i in 0 until OVER) { val w = (i + .5f) / OVER; y[c][i] = tail[c][i] * (1 - w) + y[c][i] * w }
                put(y, hop); tail = Array(2) { y[it].copyOfRange(hop, N) }
                step((k + 1.0) / parts)
            }
            put(tail, OVER); while (v.frames < song.frames) put(Array(2) { FloatArray(8192) }, 8192)
            v.finish(); m.finish()
        } }
    }

    private const val HALF = 24
    private fun table(cut: Double, phases: Int) = Array(phases + 1) { p -> FloatArray(2 * HALF) { k -> val x = k - HALF + 1 - p / phases.toDouble()
        val w = if (kotlin.math.abs(x) >= HALF) 0.0 else .5 + .5 * kotlin.math.cos(Math.PI * x / HALF); (if (kotlin.math.abs(x) < 1e-9) cut else kotlin.math.sin(Math.PI * cut * x) / (Math.PI * x) * w).toFloat() } }
    private val DOWN by lazy { table(PACE.toDouble() / RATE * .97, 147) }     // 48000 : 44100 is 160 : 147
    private val UP by lazy { table(.97, 160) }

    /** [n] samples at the model's rate from [from], which counts at that rate too. */
    private fun down(song: Pcm, from: Long, n: Int): Array<FloatArray> {
        val a = (from * 160 / 147).toInt() - HALF; val src = song.all(a, (n * 160L / 147).toInt() + 2 * HALF + 4)
        return Array(2) { c -> FloatArray(n) { i -> val pos = (from + i) * 160; val k = (pos / 147).toInt(); val t = DOWN[(pos % 147).toInt()]; val o = k - HALF + 1 - a; var s = 0f; val d = src[c]; for (j in t.indices) s += t[j] * d[o + j]; s } }
    }

    /** And back, in pieces of any size, ending after exactly [target] frames. */
    private class Back(val target: Int) {
        var buf = Array(2) { FloatArray(HALF) }; var base = -HALF.toLong(); var made = 0L
        fun write(x: Array<FloatArray>, n: Int): Array<FloatArray> {
            buf = Array(2) { buf[it] + x[it].copyOf(n) }
            val last = base + buf[0].size           // one past what is there
            var count = 0; while (made + count < target && (made + count) * 147 / 160 + HALF < last) count++
            val out = Array(2) { c -> val d = buf[c]; FloatArray(count) { i -> val pos = (made + i) * 147; val o = (pos / 160 - HALF + 1 - base).toInt(); val t = UP[(pos % 160).toInt()]; var s = 0f; for (j in t.indices) s += t[j] * d[o + j]; s } }
            made += count
            val drop = (made * 147 / 160 - HALF + 1 - base).toInt().coerceIn(0, buf[0].size); base += drop; buf = Array(2) { buf[it].copyOfRange(drop, buf[it].size) }
            return out
        }
    }
}
