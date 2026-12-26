package app.varikal.media

import android.graphics.Bitmap
import android.opengl.EGLSurface
import android.opengl.GLES30
import android.view.Surface
import app.varikal.core.Frame
import app.varikal.core.Project
import app.varikal.render.CaptionPainter
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/** Shows the project in the editor. Draws on its own thread, only when there is something new to see. */
class Screen(private var painter: CaptionPainter, private val player: Player) {
    @Volatile private var project: Project? = null
    @Volatile var frame: Frame? = null           // a shape being tried out
    @Volatile private var still = false
    /** Told on the drawing thread when the picture cannot be shown, and with null when it can again. */
    @Volatile var troubled: (String?) -> Unit = {}
    private var problem: String? = null; private var slips = 0
    private val jobs = LinkedBlockingQueue<() -> Unit>()
    private var gl: Gl? = null; private var stage: Stage? = null; private var window: EGLSurface? = null
    @Volatile private var going = true

    private val thread = Thread({
        try {
            gl = Gl(); stage = Stage(painter)
            while (going) {
                val job = if (player.playing && window != null) jobs.poll() else jobs.poll(200, TimeUnit.MILLISECONDS)
                // One thing that goes wrong must not end this thread, or the picture would stay black until the app is started again.
                try {
                    if (job != null) { job(); while (true) (jobs.poll() ?: break)() }
                    if (window != null && (player.playing || still)) { still = false; draw(); slips = 0 }
                } catch (e: Exception) {
                    android.util.Log.w("Varikal", "picture", e); stage?.forget()
                    if (slips++ < 3) { still = true; Thread.sleep(300) } else { problem = "The picture could not be shown."; troubled(problem) }
                }
            }
        } catch (e: MediaProblem) { troubled(e.message)
        } finally { stage?.close(); window?.let { gl?.drop(it) }; gl?.close() }
    }, "picture").apply { start() }

    fun show(p: Project) { project = p; refresh() }
    fun refresh() { still = true; jobs.offer {} }
    /** Forgets what is open, for when a missing file has come back. */
    fun reopen() { jobs.offer { stage?.forget(); still = true } }

    /** Uses another set of fonts from now on. */
    fun painter(p: CaptionPainter) { jobs.offer { painter = p; stage?.close(); stage = Stage(p); still = true } }

    fun surface(s: Surface?) {
        val done = java.util.concurrent.CountDownLatch(1)
        jobs.offer { window?.let { gl!!.drop(it) }; window = null; window = gl!!.windowOrNull(s); still = true; done.countDown() }
        done.await(1, TimeUnit.SECONDS)         // the system takes the old one away as soon as this returns
    }

    /** At the very end the last picture stays. */
    private fun at() = player.position.coerceAtMost((player.length - .03).coerceAtLeast(0.0))

    private fun draw() {
        val p = project ?: return; val w = window ?: return; val g = gl!!; val t = at()
        g.use(w); val (wide, high) = g.size(w)
        if (wide < 2 || high < 2) return
        stage!!.draw(p, t, wide, high, frame = frame ?: p.frame, now = { at() }) { GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0) }
        stage!!.problem.let { if (it != problem) { problem = it; troubled(it) } }; if (stage!!.hopes) still = true
        g.show(w)
        if (player.playing) stage!!.prepare(p, t)
    }

    /** One moment as a picture, for the project list. */
    fun picture(p: Project, t: Double, w: Int, h: Int, captions: Boolean = true, ready: (Bitmap) -> Unit) { jobs.offer {
        gl!!.use(null); val c = Canvas2(w, h)
        stage!!.draw(p, t, w, h, captions) { c.aim() }
        ready(c.bitmap()); c.close(); still = true
    } }

    fun close() { going = false; jobs.offer {}; thread.join(1500) }
}
