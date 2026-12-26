package app.varikal.media

import android.media.AudioFormat
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import app.varikal.audio.FilePcm
import app.varikal.audio.PcmWriter
import app.varikal.audio.RATE
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/** Turns any file's sound into plain stereo at one rate, once, and keeps it. */
class Decoder(private val folder: File) {
    private val open = HashMap<String, FilePcm>()
    /** Hears how far any reading is, whoever asked for it. */
    @Volatile var watch: (Double) -> Unit = {}

    private fun place(path: String): File {
        val f = File(path)
        val name = MessageDigest.getInstance("SHA-1").digest("$path|${f.length()}|${f.lastModified()}".toByteArray()).joinToString("") { "%02x".format(it) }.take(20)
        return File(folder, "$name.s16")
    }

    /** The sound if it is ready, without waiting. */
    @Synchronized fun ready(path: String): FilePcm? = open[path] ?: (if (path.endsWith(".s16")) File(path) else place(path)).takeIf { it.exists() }?.let { f -> FilePcm(f, false).also { open[path] = it } }

    @Synchronized
    fun get(path: String, step: (Double) -> Unit = {}): FilePcm? {
        ready(path)?.let { return it }
        if (Probe.infoOrNull(path)?.hasAudio != true) return null
        return decode(path, place(path)) { step(it); watch(it) }.also { open[path] = it }
    }

    @Synchronized fun forget() = open.clear()

    fun tidy(most: Long = 1_500_000_000) {
        var total = 0L
        for (f in (folder.listFiles() ?: return).sortedByDescending { it.lastModified() }) { total += f.length(); if (total > most && open.values.none { it.file == f }) f.delete() }
    }

    private fun decode(path: String, out: File, step: (Double) -> Unit): FilePcm {
        val x = MediaExtractor(); var codec: MediaCodec? = null
        try {
            x.setDataSource(path)
            val t = x.track("audio"); val format = x.getTrackFormat(t)
            x.selectTrack(t)
            val long = max(1L, if (format.containsKey(MediaFormat.KEY_DURATION)) format.getLong(MediaFormat.KEY_DURATION) else 1L)
            codec = MediaCodec.createDecoderByType(format.mime)
            format.setInteger(MediaFormat.KEY_PCM_ENCODING, AudioFormat.ENCODING_PCM_16BIT)
            codec.configure(format, null, null, 0); codec.start()
            PcmWriter(out, false).use { w ->
                var rate = format.int(MediaFormat.KEY_SAMPLE_RATE, RATE); var channels = format.int(MediaFormat.KEY_CHANNEL_COUNT, 2); var float = false
                var change = Change(w, rate); var fed = false; var begun = false
                val info = MediaCodec.BufferInfo()
                while (true) {
                    if (!fed) {
                        val i = codec.dequeueInputBuffer(5000)
                        if (i >= 0) {
                            val n = x.readSampleData(codec.getInputBuffer(i)!!, 0)
                            if (n < 0) { codec.queueInputBuffer(i, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM); fed = true }
                            else { codec.queueInputBuffer(i, 0, n, x.sampleTime, 0); x.advance() }
                        }
                    }
                    val o = codec.dequeueOutputBuffer(info, 5000)
                    if (o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                        val f = codec.outputFormat
                        val r = f.int(MediaFormat.KEY_SAMPLE_RATE, rate); channels = f.int(MediaFormat.KEY_CHANNEL_COUNT, channels)
                        float = f.int(MediaFormat.KEY_PCM_ENCODING, AudioFormat.ENCODING_PCM_16BIT) == AudioFormat.ENCODING_PCM_FLOAT
                        if (r != rate) { rate = r; change = Change(w, rate) }
                    } else if (o >= 0) {
                        if (info.size > 0) {
                            if (!begun) { begun = true; change.start(info.presentationTimeUs) }        // sound that starts late stays late
                            val b = codec.getOutputBuffer(o)!!; b.position(info.offset); b.limit(info.offset + info.size)
                            change.write(sides(b.order(ByteOrder.nativeOrder()), channels, float))
                            step(min(1.0, info.presentationTimeUs.toDouble() / long))
                        }
                        codec.releaseOutputBuffer(o, false)
                        if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
                    }
                }
                change.end()
                return w.finish()
            }
        } catch (e: IllegalStateException) { throw MediaProblem("The sound in ${File(path).name} could not be read.", e)
        } catch (e: java.io.IOException) { throw MediaProblem(if (folder.usableSpace < 50_000_000) "The phone's storage is full. Free some space and try again." else "The sound in ${File(path).name} could not be read.", e)
        } finally { try { codec?.release() } catch (_: IllegalStateException) {}; x.release() }
    }

    private fun sides(b: ByteBuffer, channels: Int, float: Boolean): Array<FloatArray> {
        val n = b.remaining() / (if (float) 4 else 2) / channels
        val all = FloatArray(n * channels)
        if (float) b.asFloatBuffer().get(all) else { val s = b.asShortBuffer(); for (i in all.indices) all[i] = s.get(i) / 32768f }
        val l = FloatArray(n); val r = FloatArray(n)
        for (i in 0 until n) {
            val k = i * channels
            if (channels == 1) { l[i] = all[k]; r[i] = all[k] }
            else if (channels >= 6) { val c = all[k + 2] * .707f; l[i] = (all[k] + c + all[k + 4] * .707f) * .5f; r[i] = (all[k + 1] + c + all[k + 5] * .707f) * .5f }
            else { l[i] = all[k]; r[i] = all[k + 1] }
        }
        return arrayOf(l, r)
    }

    /** Brings sound of any rate to the rate everything here works at. */
    internal class Change(private val w: PcmWriter, rate: Int) {
        private val pace = rate.toDouble() / RATE; private val same = rate == RATE
        private val half = (16 * max(1.0, pace)).toInt(); private val phases = 256
        private val taps = if (same) emptyArray() else Array(phases + 1) { p -> FloatArray(2 * half) { k ->
            val x = k - half + 1 - p / phases.toDouble(); val cut = min(1.0, 1 / pace) * .95; val c = if (kotlin.math.abs(x) >= half) 0.0 else .5 + .5 * cos(PI * x / half)
            (if (kotlin.math.abs(x) < 1e-9) cut else sin(PI * cut * x) / (PI * x) * c).toFloat() } }
        private var buf = Array(2) { FloatArray(1 shl 15) }; private var have = half; private var base = -half.toLong(); private var made = 0L
        private var skip = 0

        /** Pads the front, or drops what belongs before the beginning. */
        fun start(us: Long) {
            if (us > 2000) { var left = (us * RATE / 1_000_000).toInt(); val quiet = Array(2) { FloatArray(4096) }; while (left > 0) { val k = min(left, 4096); w.write(quiet, 0, k); left -= k } }
            else if (us < -2000) skip = (-us * RATE / 1_000_000).toInt()
        }

        private fun put(x: Array<FloatArray>, n: Int) { val s = min(skip, n); skip -= s; if (n > s) w.write(x, s, n - s) }

        fun write(x: Array<FloatArray>) {
            val n = x[0].size
            if (same) { put(x, n); return }
            if (have + n > buf[0].size) buf = Array(2) { buf[it].copyOf(2 * (have + n)) }
            for (c in 0..1) System.arraycopy(x[c], 0, buf[c], have, n)
            have += n
            val out = Array(2) { FloatArray((n / pace).toInt() + 4) }; var i = 0
            while (i < out[0].size) {
                val pos = made * pace; val k = pos.toLong(); val f = (pos - k) * phases; val p = f.toInt(); val g = (f - p).toFloat(); val s = (k - half + 1 - base).toInt()
                if (s + 2 * half > have) break
                for (c in 0..1) { val d = buf[c]; val a = taps[p]; val b = taps[p + 1]; var v = 0f; var u = 0f; for (t in a.indices) { v += a[t] * d[s + t]; u += b[t] * d[s + t] }; out[c][i] = v + (u - v) * g }
                made++; i++
            }
            put(out, i)
            val drop = ((made * pace).toLong() - half + 1 - base).toInt().coerceIn(0, have)
            for (c in 0..1) System.arraycopy(buf[c], drop, buf[c], 0, have - drop)
            have -= drop; base += drop
        }

        fun end() { if (!same) write(Array(2) { FloatArray(half) }) }
    }
}
