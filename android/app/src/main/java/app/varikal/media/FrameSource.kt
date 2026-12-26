package app.varikal.media

import android.graphics.BitmapFactory
import android.graphics.SurfaceTexture
import android.media.MediaCodec
import android.media.MediaCodecList
import android.media.MediaExtractor
import android.media.MediaFormat
import android.opengl.Matrix
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.view.Surface
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import kotlin.math.abs

/** Shows any moment of a file as a texture. Belongs to the thread that draws. */
interface FrameSource {
    val texture: Int
    val outside: Boolean
    /** From a place in the upright picture, 0..1 from the bottom left, to a place in the texture. */
    val pick: FloatArray
    /** Brings the picture to [seconds]. Returns whether there is a picture to show. */
    fun at(seconds: Double): Boolean
    fun close()
}

/** Turning by quarters around the middle, clockwise as seen. */
internal fun turned(pick: FloatArray, degrees: Int, mirror: Boolean = false): FloatArray {
    val m = FloatArray(16); Matrix.setIdentityM(m, 0)
    Matrix.translateM(m, 0, .5f, .5f, 0f)
    if (mirror) Matrix.scaleM(m, 0, -1f, 1f, 1f)
    Matrix.rotateM(m, 0, degrees.toFloat(), 0f, 0f, 1f)
    Matrix.translateM(m, 0, -.5f, -.5f, 0f)
    return FloatArray(16).also { Matrix.multiplyMM(it, 0, pick, 0, m, 0) }
}

class StillSource(path: String) : FrameSource {
    override val texture: Int; override val outside = false; override val pick: FloatArray
    init {
        val info = Probe.info(path); var small = 1
        while (maxOf(info.width, info.height) / small > 4096) small *= 2
        val b = BitmapFactory.decodeFile(path, BitmapFactory.Options().apply { inSampleSize = small }) ?: throw MediaProblem("The picture could not be opened.")
        texture = Gl.texture(); Gl.fill(texture, b); b.recycle()
        val up = FloatArray(16); Matrix.setIdentityM(up, 0); Matrix.translateM(up, 0, 0f, 1f, 0f); Matrix.scaleM(up, 0, 1f, -1f, 1f)      // bitmaps start at the top
        pick = turned(up, info.rotation)
    }
    override fun at(seconds: Double) = true
    override fun close() = Gl.delete(texture)
}

class VideoSource(private val path: String) : FrameSource {
    override val texture = Gl.texture(true)
    override val outside = true
    private var turn = FloatArray(16)
    override var pick = Shader.PLAIN
        private set
    private val x = MediaExtractor()
    private val st = SurfaceTexture(texture)
    private val surface = Surface(st)
    private var codec: MediaCodec
    private val format: MediaFormat
    private var plain = false             // on the phone's software decoder, after the fast one failed
    private val rotation: Int
    private val arrived = Semaphore(0)
    private val ear = HandlerThread("frames").apply { start() }
    private val info = MediaCodec.BufferInfo()
    private var fed = false; private var over = false; private var shown = Long.MIN_VALUE
    private var waiting = -1; private var waitingAt = 0L            // a decoded frame whose time has not come
    private val first: Long
    private var fresh = true
    private var worked = false            // has shown a picture before
    private var given = false; private var answered = false          // what this decoder has been fed, and whether anything came out

    init {
        try { x.setDataSource(path) } catch (e: java.io.IOException) { x.release(); surface.release(); st.release(); ear.quitSafely(); throw MediaProblem("${path.substringAfterLast('/')} could not be opened. It may have been moved or deleted.", e) }
        val t = x.track("video"); val f = x.getTrackFormat(t); x.selectTrack(t)
        rotation = f.int(MediaFormat.KEY_ROTATION); f.setInteger(MediaFormat.KEY_ROTATION, 0)
        first = x.sampleTime.coerceAtLeast(0)
        // Very bright recordings (HDR) are brought to normal by the phone itself, where it can.
        if (Build.VERSION.SDK_INT >= 31) f.setInteger(MediaFormat.KEY_COLOR_TRANSFER_REQUEST, MediaFormat.COLOR_TRANSFER_SDR_VIDEO)
        st.setOnFrameAvailableListener({ arrived.release() }, Handler(ear.looper))
        format = f
        plain = f.mime in SLOW
        codec = try { start() }
        catch (e: Exception) { x.release(); surface.release(); st.release(); ear.quitSafely(); throw MediaProblem("This phone cannot play the picture in ${path.substringAfterLast('/')}.", e) }
    }

    private fun start(): MediaCodec {
        val soft = if (plain) MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.firstOrNull { c -> !c.isEncoder && c.isSoftwareOnly && c.supportedTypes.any { it.equals(format.mime, true) } } else null
        val c = if (soft != null) MediaCodec.createByCodecName(soft.name) else MediaCodec.createDecoderByType(format.mime)
        try { c.configure(format, surface, null, 0); c.start() } catch (e: Exception) { c.release(); throw e }
        given = false; answered = false
        return c
    }

    /** Some phones have a fast decoder that chokes on some videos. Their plain one is slower and dependable. */
    private fun slower() {
        if (plain) throw MediaProblem("This phone could not play the picture in ${path.substringAfterLast('/')}.")
        plain = true; SLOW += format.mime; again()
    }

    /** A new decoder in place of the old one, which has stopped or which the phone has taken away. */
    private fun again() {
        codec.release()
        codec = try { start() } catch (e: Exception) { throw MediaProblem("This phone cannot play the picture in ${path.substringAfterLast('/')}.", e) }
        waiting = -1; waitingAt = 0; fed = false; over = false; shown = Long.MIN_VALUE; fresh = false
    }

    private fun seek(us: Long) {
        waiting = -1; waitingAt = 0
        // Emptying a decoder before its first answer can lose the video's headers, and then it never shows anything.
        if (answered) codec.flush() else if (given) { codec.release(); codec = start() }
        x.seekTo(us, MediaExtractor.SEEK_TO_PREVIOUS_SYNC); fed = false; over = false; shown = Long.MIN_VALUE
    }

    /** Whether going on from here is quicker than starting again at an earlier key frame. */
    private fun ahead(us: Long): Boolean {
        val now = maxOf(shown, waitingAt)
        return !fresh && us >= shown && us - now < 1_500_000
    }

    override fun at(seconds: Double): Boolean {
        val done = try { reach(seconds) } catch (_: IllegalStateException) { false }
        if (done || (over && shown != Long.MIN_VALUE)) { worked = true; return true }
        val us = (seconds * 1e6).toLong() + first
        // One that has worked is not at fault: the phone was busy, or gave the decoder to another app meanwhile.
        if (worked) { again(); x.seekTo(us, MediaExtractor.SEEK_TO_PREVIOUS_SYNC); if (try { reach(seconds) } catch (_: IllegalStateException) { false }) return true }
        if (plain) throw MediaProblem("This phone could not play the picture in ${path.substringAfterLast('/')}.")
        slower(); x.seekTo(us, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
        return try { reach(seconds) } catch (e: IllegalStateException) { throw MediaProblem("This phone could not play the picture in ${path.substringAfterLast('/')}.", e) }
    }

    private fun reach(seconds: Double): Boolean {
        val want = (seconds * 1e6).toLong() + first
        if (!ahead(want)) { if (!fresh || want > 1_000_000) seek(want); fresh = false }
        if (over) return shown != Long.MIN_VALUE
        var hold = waiting; var holdAt = waitingAt; waiting = -1
        if (hold >= 0 && holdAt > want && shown != Long.MIN_VALUE) { waiting = hold; return true }
        val patience = if (plain) 10_000_000_000 else 4_000_000_000; var until = System.nanoTime() + patience
        while (System.nanoTime() < until) {
            if (!fed) {
                val i = codec.dequeueInputBuffer(0)
                if (i >= 0) {
                    given = true
                    val n = x.readSampleData(codec.getInputBuffer(i)!!, 0)
                    if (n < 0) { codec.queueInputBuffer(i, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM); fed = true } else { codec.queueInputBuffer(i, 0, n, x.sampleTime, 0); x.advance() }
                }
            }
            val o = codec.dequeueOutputBuffer(info, 4000)
            if (o >= 0 || o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) answered = true
            if (o < 0) continue
            until = System.nanoTime() + patience      // slow is fine; only a decoder that says nothing is given up
            val end = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
            if (end && info.size == 0) { codec.releaseOutputBuffer(o, false); over = true; if (hold >= 0) show(hold, holdAt); return shown != Long.MIN_VALUE }
            // Of two neighbours, the later one is shown only once its time has come.
            if (info.presentationTimeUs > want + 1000 && (hold >= 0 || shown != Long.MIN_VALUE)) {
                waiting = o; waitingAt = info.presentationTimeUs
                if (hold >= 0) show(hold, holdAt)
                return true
            }
            if (hold >= 0) codec.releaseOutputBuffer(hold, false)
            hold = o; holdAt = info.presentationTimeUs
            if (end) { over = true; show(hold, holdAt); return true }
            if (holdAt > want) { show(hold, holdAt); return true }
        }
        if (hold >= 0) show(hold, holdAt)
        return shown != Long.MIN_VALUE
    }

    private fun show(buffer: Int, us: Long) {
        arrived.drainPermits(); codec.releaseOutputBuffer(buffer, true); shown = us
        // Frames carry their time. One that comes late from the last picture is not mistaken for this one.
        val until = System.nanoTime() + 6_000_000_000
        while (System.nanoTime() < until) {
            if (!arrived.tryAcquire(200, TimeUnit.MILLISECONDS)) continue
            st.updateTexImage(); st.getTransformMatrix(turn); pick = turned(turn, rotation)
            if (abs(st.timestamp / 1000 - us) <= 1) return
        }
        throw IllegalStateException("the frame never came")
    }

    private companion object { val SLOW: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet() }

    override fun close() {
        try { codec.stop() } catch (_: IllegalStateException) {}
        codec.release(); x.release(); surface.release(); st.release(); ear.quitSafely(); Gl.delete(texture)
    }
}
