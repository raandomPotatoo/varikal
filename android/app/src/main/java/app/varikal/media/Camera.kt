package app.varikal.media

import android.content.Context
import android.graphics.Bitmap
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraCharacteristics
import android.opengl.EGLSurface
import android.opengl.GLES30
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Range
import android.util.Size
import android.view.Surface
import androidx.annotation.OptIn
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.camera2.interop.ExperimentalCamera2Interop
import androidx.camera.core.CameraSelector
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.AspectRatioStrategy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import app.varikal.audio.RATE
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.math.abs

/**
 * The phone's camera. Every picture goes through here to the screen and, while filming, to a file,
 * so the exact moment of the first one is known and it can be put in time with the voice.
 */
class Camera(private val context: Context, private val owner: LifecycleOwner, private val most: Size = Size(1920, 1080), private val problem: (String) -> Unit) {
    class Take(val file: File, val began: Long, val seconds: Double)

    private val thread = HandlerThread("camera").apply { start() }
    private val on = Handler(thread.looper)
    private lateinit var gl: Gl; private lateinit var stage: Stage
    private val able get() = ::stage.isInitialized          // whether the phone's graphics could be started
    private var texture = 0; private var st: SurfaceTexture? = null
    private var window: EGLSurface? = null
    private var size = 1080 to 1920; private var turn = 0
    @Volatile var front = true; private set
    @Volatile var running = false; private set

    private class Reel(val file: File, val mp4: Mp4, val video: Encoder, val surface: Surface, val window: EGLSurface, val w: Int, val h: Int, val sound: Encoder?) { @Volatile var first = 0L; var last = 0L; var heard = -1L }
    @Volatile private var reel: Reel? = null
    val filming get() = reel != null
    private var small: Canvas2? = null; @Volatile private var peek: ((ByteArray) -> Unit)? = null; private var peeked = 0L; @Volatile private var wide = 300

    init { on.post { try { gl = Gl(); stage = Stage(app.varikal.render.CaptionPainter(app.varikal.render.Fonts(context.assets, File("")))) ; texture = Gl.texture(true) } catch (e: MediaProblem) { problem(e.message!!) } } }

    fun screen(s: Surface?) { val done = java.util.concurrent.CountDownLatch(1); on.post { if (able) { window?.let { gl.drop(it) }; window = gl.windowOrNull(s) }; done.countDown() }; done.await(1, java.util.concurrent.TimeUnit.SECONDS) }

    /** Small pictures of what the camera sees, a few times a second, with [side] pixels on the longer side. */
    fun watch(side: Int = 300, use: ((ByteArray) -> Unit)?) { wide = side; peek = use }

    @OptIn(ExperimentalCamera2Interop::class)
    fun start(front: Boolean, rotation: Int) {
        this.front = front
        val wait = ProcessCameraProvider.getInstance(context)
        wait.addListener({
            try {
                val cameras = wait.get(); val want = if (front) CameraSelector.DEFAULT_FRONT_CAMERA else CameraSelector.DEFAULT_BACK_CAMERA
                val which = if (cameras.hasCamera(want)) want else if (cameras.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA)) CameraSelector.DEFAULT_BACK_CAMERA else CameraSelector.DEFAULT_FRONT_CAMERA
                val show = Preview.Builder().setTargetRotation(rotation).setTargetFrameRate(Range(30, 30)).setResolutionSelector(ResolutionSelector.Builder().setAspectRatioStrategy(AspectRatioStrategy.RATIO_16_9_FALLBACK_AUTO_STRATEGY)
                    .setResolutionStrategy(ResolutionStrategy(most, ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER)).build()).build()
                val sensor = Camera2CameraInfo.from(cameras.getCameraInfo(which)).getCameraCharacteristic(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90
                show.setSurfaceProvider(ContextCompat.getMainExecutor(context)) { ask ->
                    on.post {
                        val t = SurfaceTexture(texture).also { it.setDefaultBufferSize(ask.resolution.width, ask.resolution.height); it.setOnFrameAvailableListener({ x -> frame(x) }, on) }
                        val surface = Surface(t); st = t
                        // The system stands the picture upright for a phone held normally; the rest is up to us.
                        turn = (360 - 90 * rotation) % 360
                        val side = (sensor % 180 != 0) != (turn % 180 != 0)
                        size = if (side) ask.resolution.height to ask.resolution.width else ask.resolution.width to ask.resolution.height
                        ask.provideSurface(surface, { on.post(it) }) { surface.release(); t.release(); if (st === t) st = null }
                    }
                }
                cameras.unbindAll(); cameras.bindToLifecycle(owner, which, show); running = true
            } catch (e: Exception) { problem("The camera could not be started. Another app may be using it.") }
        }, ContextCompat.getMainExecutor(context))
    }

    fun stop() { running = false; val wait = ProcessCameraProvider.getInstance(context); wait.addListener({ try { wait.get().unbindAll() } catch (_: Exception) {} }, ContextCompat.getMainExecutor(context)) }

    private val pick = FloatArray(16)
    private fun frame(t: SurfaceTexture) {
        if (t !== st || !able) return
        gl.use(window); t.updateTexImage(); t.getTransformMatrix(pick)
        val seen = turned(pick, turn); val now = moment(t.timestamp)
        window?.let { w -> val (a, b) = gl.size(w); GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0); stage.plain(texture, true, seen, size, a, b); gl.show(w) }
        reel?.let { r ->
            try {
                gl.use(r.window); GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
                // The front camera is shown like a mirror, but filmed the way others see you.
                stage.plain(texture, true, turned(pick, turn, front), size, r.w, r.h)
                if (r.first == 0L) r.first = now
                if (now > r.last) { r.last = now; gl.show(r.window, now - r.first); r.video.drain() }
            } catch (e: IllegalStateException) { problem("The phone stopped filming.") }
        }
        val p = peek
        if (p != null && now - peeked > if (reel != null) 700_000_000L else 330_000_000L) {
            peeked = now; gl.use(null)
            val k = wide.toFloat() / maxOf(size.first, size.second); val w = (size.first * k).toInt(); val h = (size.second * k).toInt()
            val c = small?.takeIf { it.w == w && it.h == h } ?: Canvas2(w, h).also { small?.close(); small = it }
            c.aim(); stage.plain(texture, true, turned(pick, turn, front), size, w, h)
            val out = ByteArrayOutputStream(); c.bitmap().compress(Bitmap.CompressFormat.JPEG, if (wide > 400) 90 else 60, out); p(out.toByteArray())
        }
    }

    /** Cameras count from one of two clocks; everything here uses the one sound uses. */
    private fun moment(t: Long): Long { val a = System.nanoTime(); val b = SystemClock.elapsedRealtimeNanos(); return if (abs(a - t) <= abs(b - t)) t else t - b + a }

    /** Starts filming. With a [mic], the video gets its sound too. */
    fun film(to: File, mic: Microphone?, started: (Boolean) -> Unit) { on.post {
        try {
            val mp4 = Mp4(to, if (mic != null) 2 else 1); val (w, h) = size
            val (enc, surface) = Encoder.picture(w, h, 30.0, if (w * h > 1_500_000) 16_000_000 else 9_000_000, mp4)
            val r = Reel(to, mp4, enc, surface, gl.window(surface), w, h, if (mic != null) Encoder.sound(192_000, mp4) else null)
            mic?.listen { x, n, at -> hear(r, x, n, at) }
            reel = r; started(true)
        } catch (e: Exception) { android.util.Log.w("Varikal", "filming", e); problem((e as? MediaProblem)?.message ?: "The phone could not start filming."); started(false) }
    } }

    private fun hear(r: Reel, x: ShortArray, n: Int, at: Long) {
        val first = r.first; if (first == 0L || r.sound == null) return
        if (r.heard < 0) { if (at < first) return; r.heard = (at - first) * RATE / 1_000_000_000 }
        val late = (at - first) * RATE / 1_000_000_000 - r.heard; if (late > RATE / 20) r.heard += late        // sound the phone dropped
        val b = FloatArray(n) { x[it] / 32768f }
        synchronized(r) { try { r.sound.sound(arrayOf(b, b), n, r.heard, false) } catch (_: IllegalStateException) {} ; r.heard += n }
    }

    /** Ends the film and hands it over, or null when there is nothing in it. */
    fun cut(mic: Microphone?, keep: Boolean = true, done: (Take?) -> Unit) { mic?.listen(null); on.post {
        val r = reel; reel = null
        if (r == null) { done(null); return@post }
        var take: Take? = null
        try {
            if (keep && r.first > 0) {
                r.video.codec.signalEndOfInputStream(); r.video.drain(true)
                // A film whose sound broke off is still a film.
                try { synchronized(r) { r.sound?.let { it.sound(Array(2) { FloatArray(1024) }, 1024, maxOf(0, r.heard), true); it.drain(true) } } }
                catch (e: Exception) { android.util.Log.w("Varikal", "the sound of the film", e) }
                r.mp4.finish(); take = Take(r.file, r.first, (r.last - r.first) / 1e9)
            }
        } catch (e: Exception) { android.util.Log.w("Varikal", "film", e); problem("The film could not be saved. ${e.message ?: ""}".trim()) }
        finally { gl.drop(r.window); r.surface.release(); r.video.close(); r.sound?.close(); r.mp4.drop(); if (take == null) r.file.delete() }
        done(take)
    } }

    fun close() { stop(); if (filming) cut(null, false) {}; on.post { st = null         // frames still on their way are ignored
        if (able) { window?.let { gl.drop(it) }; small?.close(); stage.close(); gl.close() }; thread.quitSafely() } }
}
