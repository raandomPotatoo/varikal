package app.varikal.audio

import java.io.Closeable
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.MappedByteBuffer
import java.nio.channels.FileChannel
import kotlin.math.max
import kotlin.math.min

const val RATE = 48_000

/** Two sides of sound, read a stretch at a time. Songs stay on the disk, so long ones do not fill the memory. */
interface Pcm {
    val frames: Int

    /** Fills [out] from [at] with [n] frames starting at [from]. Whatever lies outside the sound is silence. */
    fun read(from: Int, out: Array<FloatArray>, at: Int, n: Int)

    fun all(from: Int = 0, n: Int = frames): Array<FloatArray> = Array(2) { FloatArray(n) }.also { read(from, it, 0, n) }
}

class MemPcm(private val data: Array<FloatArray>) : Pcm {
    override val frames get() = data[0].size
    override fun read(from: Int, out: Array<FloatArray>, at: Int, n: Int) = copyIn(from, frames, out, at, n) { a, i, k ->
        for (c in 0..1) System.arraycopy(data[c], a, out[c], i, k)
    }
}

private inline fun copyIn(from: Int, frames: Int, out: Array<FloatArray>, at: Int, n: Int, copy: (Int, Int, Int) -> Unit) {
    val a = max(0, from); val b = min(frames, from + n)
    if (a > from || b < from + n) for (c in 0..1) out[c].fill(0f, at, at + n)
    if (b > a) copy(a, at + a - from, b - a)
}

/** A plain file of stereo samples: 16 bit for decoded sound, or floating point for steps in between. */
class FilePcm(val file: File, private val float: Boolean) : Pcm {
    private val step = if (float) 8 else 4
    override val frames = (file.length() / step).toInt()
    // One map covers at most 2 GB, which is three hours of 16 bit sound.
    private val map: MappedByteBuffer? = if (frames == 0) null else RandomAccessFile(file, "r").use { it.channel.map(FileChannel.MapMode.READ_ONLY, 0, frames.toLong() * step) }
        .also { it.order(ByteOrder.LITTLE_ENDIAN) }

    override fun read(from: Int, out: Array<FloatArray>, at: Int, n: Int) = copyIn(from, frames, out, at, n) { a, i, k ->
        val m = map!!; val l = out[0]; val r = out[1]
        var p = a * step
        if (float) for (x in i until i + k) { l[x] = m.getFloat(p); r[x] = m.getFloat(p + 4); p += 8 }
        else for (x in i until i + k) { l[x] = m.getShort(p) / 32768f; r[x] = m.getShort(p + 2) / 32768f; p += 4 }
    }
}

/** Writes the files that [FilePcm] reads. The file only gets its name once it is whole. */
class PcmWriter(private val target: File, private val float: Boolean) : Closeable {
    private val part = File(target.path + ".part")
    private val out: FileChannel = run { target.parentFile?.mkdirs(); part.outputStream().channel }
    private var buf = ByteBuffer.allocateDirect(1 shl 16).order(ByteOrder.LITTLE_ENDIAN)
    var frames = 0
        private set

    fun write(data: Array<FloatArray>, at: Int = 0, n: Int = data[0].size) {
        for (i in at until at + n) {
            if (buf.remaining() < 8) flush()
            for (c in 0..1) if (float) buf.putFloat(data[c][i]) else buf.putShort((data[c][i] * 32768f + if (data[c][i] >= 0) .5f else -.5f).coerceIn(-32768f, 32767f).toInt().toShort())
        }
        frames += n
    }

    private fun flush() { buf.flip(); while (buf.hasRemaining()) out.write(buf); buf.clear() }

    fun finish(): FilePcm { flush(); out.close(); target.delete(); check(part.renameTo(target)) { "The sound could not be saved." }; return FilePcm(target, float) }
    override fun close() { if (out.isOpen) { out.close(); part.delete() } }
}

/** Goes through a sound in blocks. [step] hears how far it is and may throw to stop. */
inline fun Pcm.blocks(size: Int = 8192, step: (Double) -> Unit = {}, use: (Array<FloatArray>, Int, Int) -> Unit) {
    val buf = Array(2) { FloatArray(size) }
    var at = 0
    while (at < frames) {
        val n = min(size, frames - at)
        read(at, buf, 0, n)
        use(buf, at, n)
        at += n
        step(at.toDouble() / frames)
    }
}

/** Mono at another rate, for the listening model. A windowed-sinc filter keeps what would fold back out. */
fun Pcm.mono(rate: Int, from: Int = 0, n: Int = frames - from): FloatArray {
    val ratio = RATE.toDouble() / rate
    val out = FloatArray(Math.round(n / ratio).toInt())
    val half = (12 * max(1.0, ratio)).toInt(); val cut = min(1.0, 1 / ratio) * 0.94
    val phases = if (RATE % rate == 0) 1 else 64
    val taps = Array(phases) { p -> FloatArray(2 * half) { k -> val x = k - half + 1 - p / phases.toDouble()
        val w = 0.5 + 0.5 * kotlin.math.cos(Math.PI * x / half); (if (kotlin.math.abs(x) < 1e-9) cut else kotlin.math.sin(Math.PI * cut * x) / (Math.PI * x) * w).toFloat() } }
    val size = 1 shl 15
    val buf = Array(2) { FloatArray(size + 2 * half + 2) }
    var i = 0; var base = Int.MIN_VALUE
    while (i < out.size) {
        val pos = i * ratio; val k = pos.toInt()
        if (base == Int.MIN_VALUE || k - half + 1 + 2 * half > base + buf[0].size) { base = k - half + 1; read(from + base, buf, 0, buf[0].size); for (x in buf[0].indices) buf[0][x] = (buf[0][x] + buf[1][x]) / 2 }
        val t = taps[((pos - k) * phases).toInt()]; val m = buf[0]; val o = k - half + 1 - base
        var sum = 0f
        for (x in t.indices) sum += t[x] * m[o + x]
        out[i++] = sum
    }
    return out
}

/** The loudest sample in every 1/200 second, for drawing the waveform. */
fun Pcm.peaks(): FloatArray {
    val step = RATE / 200
    val out = FloatArray(max(1, frames / step))
    blocks(step * 40) { b, at, n -> for (i in 0 until n) { val k = (at + i) / step; if (k < out.size) out[k] = max(out[k], max(kotlin.math.abs(b[0][i]), kotlin.math.abs(b[1][i]))) } }
    val top = max(1e-6f, out.max())
    for (i in out.indices) out[i] /= top
    return out
}
