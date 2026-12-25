package app.varikal.media

import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.opengl.GLES30
import app.varikal.audio.Kitchen
import app.varikal.audio.Output
import app.varikal.audio.RATE
import app.varikal.core.Project
import app.varikal.render.CaptionPainter
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** Collects what the encoders make and writes the MP4 once every track is known. */
class Mp4(file: File, private val tracks: Int) {
    private val mux = MediaMuxer(file.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
    private var known = 0; private var going = false
    private class Kept(val track: Int, val data: ByteBuffer, val info: MediaCodec.BufferInfo)
    private val early = mutableListOf<Kept>()

    @Synchronized fun add(f: MediaFormat): Int = mux.addTrack(f).also { if (++known == tracks) { mux.start(); going = true; for (k in early) mux.writeSampleData(k.track, k.data, k.info); early.clear() } }
    @Synchronized fun write(track: Int, data: ByteBuffer, info: MediaCodec.BufferInfo) {
        if (going) { mux.writeSampleData(track, data, info); return }
        val d = ByteBuffer.allocate(info.size); data.position(info.offset); data.limit(info.offset + info.size); d.put(data); d.flip()
        early += Kept(track, d, MediaCodec.BufferInfo().apply { set(0, info.size, info.presentationTimeUs, info.flags) })
    }
    @Synchronized fun finish() { if (going) mux.stop(); mux.release() }
    fun drop() { try { mux.release() } catch (_: IllegalStateException) {} }
}

/** One encoder and its track in the file. */
class Encoder(val codec: MediaCodec, private val to: Mp4) {
    private var track = -1; private val info = MediaCodec.BufferInfo(); private var over = false
    /** Leaves out this much from the beginning, in microseconds. */
    var lead = 0L
    /** Hands on what is finished. With [end], waits for the last of it. */
    fun drain(end: Boolean = false) {
        if (over) return            // the last of it may already have come with an earlier call
        var until = System.nanoTime() + 30_000_000_000
        while (true) {
            val o = codec.dequeueOutputBuffer(info, if (end) 10_000 else 0)
            if (o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) track = to.add(codec.outputFormat)
            else if (o >= 0) {
                if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0 && info.size > 0 && info.presentationTimeUs > lead - 500) { info.presentationTimeUs = max(0, info.presentationTimeUs - lead); to.write(track, codec.getOutputBuffer(o)!!, info) }
                val last = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                codec.releaseOutputBuffer(o, false); until = System.nanoTime() + 30_000_000_000      // slow is fine, silent is not
                if (last) { over = true; return }
            } else if (!end) return
            else if (System.nanoTime() > until) throw MediaProblem("The phone's video encoder stopped answering.")
        }
    }
    fun close() { try { codec.stop() } catch (_: IllegalStateException) {}; codec.release() }

    /** Feeds sound to the encoder, waiting for room. [at] is the first frame's place. */
    fun sound(x: Array<FloatArray>, n: Int, at: Long, end: Boolean) {
        var done = 0
        do {
            val i = codec.dequeueInputBuffer(20_000)
            if (i < 0) { drain(); continue }
            val b = codec.getInputBuffer(i)!!.order(ByteOrder.nativeOrder()); b.clear()
            val k = min(n - done, b.remaining() / 4)
            for (f in done until done + k) for (c in 0..1) b.putShort((x[c][f] * 32767f).roundToInt().coerceIn(-32768, 32767).toShort())
            codec.queueInputBuffer(i, 0, k * 4, (at + done) * 1_000_000 / RATE, if (end && done + k == n) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0)
            done += k; drain()
        } while (done < n)
    }

    companion object {
        fun picture(w: Int, h: Int, fps: Double, bits: Int, to: Mp4, keySeconds: Float = 1f): Pair<Encoder, android.view.Surface> {
            val f = MediaFormat.createVideoFormat("video/avc", w, h).apply {
                setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
                setInteger(MediaFormat.KEY_BIT_RATE, bits); setFloat(MediaFormat.KEY_FRAME_RATE, fps.toFloat()); setFloat(MediaFormat.KEY_I_FRAME_INTERVAL, keySeconds)
                setInteger(MediaFormat.KEY_COLOR_STANDARD, MediaFormat.COLOR_STANDARD_BT709); setInteger(MediaFormat.KEY_COLOR_RANGE, MediaFormat.COLOR_RANGE_LIMITED); setInteger(MediaFormat.KEY_COLOR_TRANSFER, MediaFormat.COLOR_TRANSFER_SDR_VIDEO)
            }
            val c = MediaCodec.createEncoderByType("video/avc")
            val can = c.codecInfo.getCapabilitiesForType("video/avc")
            f.setInteger(MediaFormat.KEY_BIT_RATE, can.videoCapabilities.bitrateRange.clamp(bits))
            // The better profile first; a few phones only take the plain one.
            for (profile in intArrayOf(MediaCodecInfo.CodecProfileLevel.AVCProfileHigh, 0)) {
                if (profile != 0) { val level = can.profileLevels.filter { it.profile == profile }.maxOfOrNull { it.level } ?: continue; f.setInteger(MediaFormat.KEY_PROFILE, profile); f.setInteger(MediaFormat.KEY_LEVEL, level) }
                else { f.removeKey(MediaFormat.KEY_PROFILE); f.removeKey(MediaFormat.KEY_LEVEL) }
                try { c.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE); val s = c.createInputSurface(); c.start(); return Encoder(c, to) to s }
                catch (e: Exception) { c.reset(); if (profile == 0) { c.release(); throw MediaProblem("This phone cannot save a video of $w by $h. Choose Instagram, which is smaller.", e) } }
            }
            error("unreachable")
        }

        fun sound(bits: Int, to: Mp4): Encoder {
            val f = MediaFormat.createAudioFormat("audio/mp4a-latm", RATE, 2).apply { setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC); setInteger(MediaFormat.KEY_BIT_RATE, bits); setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 32768) }
            val c = MediaCodec.createEncoderByType("audio/mp4a-latm"); c.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE); c.start()
            return Encoder(c, to)
        }

        @Volatile private var late = -1
        /**
         * How many frames later sound comes out of this phone's encoder than it went in. They all put some silence in front, and do not
         * say how much; left in, it would make every saved video's sound late. Found once by sending a short noise through.
         */
        fun late(folder: File): Int {
            if (late >= 0) return late
            val own = File(folder, "late-${System.nanoTime()}").apply { mkdirs() }; val f = File(own, "a.m4a"); val from = 9600; val long = 4800; val r = java.util.Random(7)
            val x = FloatArray(28800); for (i in 0 until long) x[from + i] = r.nextFloat() - .5f
            try {
                val to = Mp4(f, 1); val e = sound(320_000, to)
                try { e.sound(arrayOf(x, x), x.size, 0, true); e.drain(true); to.finish() } finally { e.close() }
                val back = Decoder(own).get(f.path)!!; val y = Array(2) { FloatArray(back.frames) }; back.read(0, y, 0, back.frames)
                var best = 0f; var at = 0
                for (d in 0 until min(6000, back.frames - from - long)) { var c = 0f; for (i in 0 until long) c += x[from + i] * y[0][from + d + i]; if (c > best) { best = c; at = d } }
                late = at
            } catch (e: Exception) { if (e is InterruptedException) throw e; late = 2048 }       // what Android's own encoder does
            finally { own.deleteRecursively() }
            return late
        }
    }
}

class SaveOptions(val quality: String = "master", val start: Double? = null, val end: Double? = null, val shortSide: Int = 0, val loudness: Double? = null)

object Export {
    val QUALITIES = linkedMapOf("master" to ("Best quality" to "Looks like the original and plays everywhere. The size of your video."),
        "instagram" to ("Instagram" to "At most 1080 pixels wide, for a quick upload."), "small" to ("Small" to "720 pixels wide, for sending in a chat."))

    /** The size of the saved video. */
    fun size(p: Project, o: SaveOptions): Pair<Int, Int> {
        val (w, h) = p.canvas(Probe.infoOrNull(p.video))
        val short = min(w, h).coerceAtLeast(2)
        val want = when { o.quality == "instagram" -> min(short, 1080); o.quality == "small" -> min(short, 720); o.shortSide > short -> o.shortSide; else -> min(short, 2160) }
        fun even(x: Double) = max(2, (x / 2).roundToInt() * 2)
        return even(w.toDouble() * want / short) to even(h.toDouble() * want / short)
    }

    private fun fits(w: Int, h: Int, fps: Double): Boolean = android.media.MediaCodecList(android.media.MediaCodecList.REGULAR_CODECS).codecInfos.any { c -> c.isEncoder && "video/avc" in c.supportedTypes.map { it.lowercase() } &&
        c.getCapabilitiesForType("video/avc").videoCapabilities.let { it.areSizeAndRateSupported(w, h, fps) } }

    fun save(p: Project, o: SaveOptions, out: File, kitchen: Kitchen, painter: CaptionPainter, step: (Double, String) -> Unit) {
        val info = Probe.info(p.video)
        if (p.shots.isEmpty()) throw MediaProblem("There is no picture left in this project.")
        val lo = max(0.0, p.shots.minOf { it.offset }); val hi = p.length(info.copy(width = max(1, info.width)))
        val start = (o.start ?: lo).coerceIn(lo, hi); val end = (o.end ?: hi).coerceIn(start, hi)
        if (end - start < 0.1) throw MediaProblem("There is no picture in the part you chose to save.")
        val pace = p.fx.rate
        val source = p.shots.mapNotNull { Probe.infoOrNull(p.fileOf(it)) }.filter { !it.image }.maxOfOrNull { it.fps } ?: 30.0
        var fps = min(60.0, source * pace)
        var (w, h) = size(p, o)
        while (!fits(w, h, fps)) {      // what this phone cannot encode is made smaller, never refused
            if (fps > 31) { fps = min(30.0, fps / 2); continue }
            if (min(w, h) <= 480) break
            w = (w * 3 / 4) / 2 * 2; h = (h * 3 / 4) / 2 * 2
        }
        val each = when (o.quality) { "master" -> .30; "youtube" -> .22; "small" -> .10; else -> .16 }
        val bits = (w.toDouble() * h * min(fps, 30.0) * each * if (fps > 31) 1.5 else 1.0).toInt().coerceIn(1_000_000, 80_000_000)
        val need = ((bits + 320_000) / 8.0 * (end - start) / pace * 1.2).toLong() + 50_000_000
        if (out.parentFile!!.usableSpace < need) throw MediaProblem("There is not enough free space. About ${need / 1_000_000} MB is needed.")

        step(0.0, "Preparing the sound")
        val length = p.length(info.copy(width = max(1, info.width)))
        val sound = kitchen.sound(p, length) { step(it * .1, "Preparing the sound") }?.let { Output(it, p.fx, o.loudness) }
        val part = File(out.path + ".part"); part.delete()
        val mp4 = Mp4(part, if (sound != null) 2 else 1)
        val gl = Gl(); var stage: Stage? = null; var video: Encoder? = null; var audio: Encoder? = null; var window: android.opengl.EGLSurface? = null; var surface: android.view.Surface? = null
        try {
            stage = Stage(painter)
            val made = Encoder.picture(w, h, fps, bits, mp4, if (o.quality == "youtube") .5f else 1f); video = made.first; surface = made.second
            window = gl.window(surface)
            // Whole packets of the encoder's own silence are left out of the file, and the rest is made up by starting a little further on.
            val late = if (sound != null) Encoder.late(out.parentFile!!) else 0
            if (sound != null) audio = Encoder.sound(320_000, mp4).also { it.lead = late / 1024 * 1024L * 1_000_000 / RATE }
            val total = max(1, ((end - start) / pace * fps).roundToInt())
            val first = (start / pace * RATE).roundToInt() + late % 1024; val frames = ((end - start) / pace * RATE).roundToInt() + late / 1024 * 1024; var heard = 0
            // Effects with a memory, such as echoes, need to have heard what came before the part being saved.
            val block = Array(2) { FloatArray(4096) }
            if (sound != null) { var at = max(0, first - 4 * RATE); while (at < first) { val n = min(4096, first - at); sound.read(at, block, n); at += n } }
            for (n in 0 until total) {
                if (Thread.interrupted()) throw InterruptedException()
                val t = start + n / fps * pace
                gl.use(window)
                stage.draw(p, t, w, h) { GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0) }
                stage.problem?.let { throw MediaProblem(it) }
                gl.show(window, (n / fps * 1e9).toLong()); video.drain()
                val until = min(frames, ((n + 1) / fps * RATE).toInt() + RATE / 4 + late)
                while (audio != null && heard < until) { val k = min(4096, frames - heard); sound!!.read(first + heard, block, k); heard += k; audio.sound(block, k, (heard - k).toLong(), heard == frames) }
                if (n % 5 == 0) step(.1 + .89 * n / total, "Saving the video")
            }
            while (audio != null && heard < frames) { val k = min(4096, frames - heard); sound!!.read(first + heard, block, k); heard += k; audio.sound(block, k, (heard - k).toLong(), heard == frames) }
            video.codec.signalEndOfInputStream(); video.drain(true); audio?.drain(true)
            mp4.finish()
            if (!part.renameTo(out)) throw MediaProblem("The video could not be saved.")
        } catch (e: IllegalStateException) { throw MediaProblem("The phone's video encoder stopped. Close other apps that use video and try again.", e)
        } finally {
            stage?.close(); window?.let { gl.drop(it) }; surface?.release(); video?.close(); audio?.close(); gl.close(); mp4.drop(); part.delete()
        }
        step(1.0, "Saved")
    }
}
