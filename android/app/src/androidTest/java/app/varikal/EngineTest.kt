package app.varikal

import android.graphics.Bitmap
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import app.varikal.audio.*
import app.varikal.core.*
import app.varikal.media.*
import app.varikal.render.*
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.math.abs

/** Runs the real decoders, graphics and encoders of a device on the practice song. */
@RunWith(AndroidJUnit4::class)
class EngineTest {
    private val c = InstrumentationRegistry.getInstrumentation().targetContext
    private val dir = File(c.getExternalFilesDir(null), "test").apply { mkdirs() }
    private val song = File(dir, "ml.mp4")
    private lateinit var painter: CaptionPainter
    private val decoder = Decoder(File(dir, "sound")); private val kitchen = Kitchen(File(dir, "kitchen")) { decoder.get(it) }

    @Before fun prepare() {
        c.assets.open("example/ml.mp4").use { i -> song.outputStream().use { i.copyTo(it) } }
        painter = CaptionPainter(Fonts(c.assets, File(dir, "fonts")))
    }

    private fun project() = Project(song.path).apply {
        val long = Probe.info(song.path).duration; shots[0].end = long; sounds[0].end = long
        cues = JSON.parseToJsonElement(c.assets.open("example/songs.json").reader().readText()).jsonObject["ml"]!!.jsonArray.map { l -> Cue.of(l.jsonArray.map { w -> Word(w.jsonArray[0].jsonPrimitive.content, w.jsonArray[2].jsonPrimitive.double, w.jsonArray[3].jsonPrimitive.double) }) }.toMutableList()
    }

    private fun draw(p: Project, t: Double, w: Int, h: Int): Bitmap { val gl = Gl(); val s = Stage(painter); val f = Canvas2(w, h); s.draw(p, t, w, h) { f.aim() }; assertNull(s.problem); return f.bitmap().also { s.close(); f.close(); gl.close() } }
    /** Saves the picture for a look, and makes sure there is one. */
    private fun keep(b: Bitmap, name: String) { var lit = 0; for (y in 0 until b.height step 9) for (x in 0 until b.width step 9) if (b.getPixel(x, y) and 0xffffff != 0) lit++; assertTrue("$name is black", lit > b.width * b.height / 81 / 4)
        File(dir, "$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }
    private fun off(a: Bitmap, b: Bitmap): Double { var s = 0L; var n = 0; for (y in 0 until a.height step 5) for (x in 0 until a.width step 5) { val p = a.getPixel(x, y); val q = b.getPixel(x, y); for (k in listOf(0, 8, 16)) s += abs((p shr k and 255) - (q shr k and 255)); n += 3 }; return s.toDouble() / n }

    @Test fun framesAreRight() {
        val p = project(); val i = Probe.info(song.path); Log.i("VK", "info $i")
        keep(draw(p, 6.0, i.width / 2, i.height / 2), "plain")
        p.grade = Grade(warmth = 40.0, contrast = 20.0, vignette = 60.0, saturation = 20.0, sharpness = 30.0); p.style = lookOf("Karaoke")
        keep(draw(p, 6.0, i.width / 2, i.height / 2), "graded")
        p.grade = Grade(); p.frame = Frame("1:1", "blur"); p.shots[0].turn = 90; keep(draw(p, 6.0, 540, 540), "turned")
        p.shots[0].turn = 0; p.shots[0].mirror = true; p.shots[0].zoom = .7; p.shots[0].x = .1; p.frame = Frame("16:9", "crop"); keep(draw(p, 6.0, 960, 540), "zoomed")
        // Any moment must look the same whether it is reached by playing or by jumping.
        val gl = Gl(); val s = Stage(painter); val f = Canvas2(270, 480); val q = project()
        fun at(t: Double): Bitmap { s.draw(q, t, 270, 480) { f.aim() }; return f.bitmap() }
        val later = at(9.0); at(2.0); for (k in 0..12) at(8.5 + k * .04); at(8.96); val again = at(9.0); assertTrue("jump and play differ by ${off(later, again)}", off(later, again) < .5)
        assertTrue("a second apart is not the same", off(later, at(1.0)) > 1); s.close(); gl.close()
    }

    /** Turning the phone or leaving the app can take the place on screen away before its turn. The picture must come back with the next one. */
    @Test fun previewOutlivesItsPlaceOnScreen() {
        val told = java.util.Collections.synchronizedList(ArrayList<String?>()); val v = Screen(painter, Player()); v.troubled = { told += it }; v.show(project())
        fun picture() { val got = java.util.concurrent.ArrayBlockingQueue<Bitmap>(1); v.picture(project(), 3.0, 180, 320) { got.offer(it) }; val b = got.poll(60, java.util.concurrent.TimeUnit.SECONDS); assertNotNull("no picture, $told", b); keep(b!!, "again") }
        picture()
        val t = android.graphics.SurfaceTexture(0); val gone = android.view.Surface(t); gone.release(); t.release(); v.surface(gone); picture()
        val left = android.graphics.SurfaceTexture(0); val torn = android.view.Surface(left); left.release(); v.surface(torn); v.refresh(); picture(); torn.release()      // taken away from the other side
        v.show(project().also { it.shots[0].path = "/nowhere/gone.mp4" }); v.surface(null); picture()
        v.close()
    }

    /** Jumping about in long videos of other kinds. Put them in the test folder as jump-*.mp4; without any there is nothing to do. */
    @Test fun jumpsInLongVideos() {
        for (f in dir.listFiles { f -> f.name.startsWith("jump-") }.orEmpty().sorted()) {
            val gl = Gl(); val v = VideoSource(f.path); val end = Probe.info(f.path).duration
            try { for (t in listOf(0.0, 4.0, 5.2, 60.0, 60.04, 61.0, 7.0, end / 2, end - .02, 1.0)) { val t0 = System.nanoTime(); val ok = v.at(t); Log.i("VK", "${f.name} at $t: $ok after ${(System.nanoTime() - t0) / 1_000_000} ms"); assertTrue("${f.name} at $t", ok) }
            } catch (e: MediaProblem) { throw AssertionError("${f.name}: ${e.message}", e) } finally { v.close(); gl.close() }
        }
    }

    /** Opening a video part of the way in once lost its headers now and then, and the picture stayed black. */
    @Test fun opensPartWay() {
        val p = project()
        repeat(4) { k ->
            val gl = Gl(); val s = Stage(painter); val f = Canvas2(180, 320)
            s.draw(p, 6.0, 180, 320, false) { f.aim() }
            val b = f.bitmap(); assertTrue("try $k is black, ${s.problem}", b.getPixel(90, 40) and 0xffffff != 0)
            s.close(); f.close(); gl.close()
        }
    }

    /** The microphone and the player must tell the same time, or a voice lands in the wrong place. */
    @Test fun microphoneClock() {
        val i = InstrumentationRegistry.getInstrumentation(); i.uiAutomation.grantRuntimePermission(i.targetContext.packageName, android.Manifest.permission.RECORD_AUDIO)
        val m = app.varikal.media.Microphone(i.targetContext, null); assertTrue("no microphone", m.works); m.start(); Thread.sleep(1500)
        val f = File(i.targetContext.cacheDir, "voice.wav"); val t0 = System.nanoTime(); m.keep(f); Thread.sleep(3000); val long = m.done(); val off = (m.began - t0) / 1e9; m.close()
        Log.i("VK", "voice of $long s, began $off s after it was asked for")
        assertEquals(0.0, off, .5); assertTrue("only $long s", long > 1.5)
    }

    /** Films a few seconds with sound. Small, as an emulator has no fast encoder. */
    @Test fun cameraFilms() {
        val i = InstrumentationRegistry.getInstrumentation(); val c = i.targetContext
        for (p in listOf(android.Manifest.permission.RECORD_AUDIO, android.Manifest.permission.CAMERA)) i.uiAutomation.grantRuntimePermission(c.packageName, p)
        val owner = object : androidx.lifecycle.LifecycleOwner { override val lifecycle = androidx.lifecycle.LifecycleRegistry(this) }
        var told: String? = null; val cam = Camera(c, owner, android.util.Size(320, 240)) { told = it }; val mic = Microphone(c, null); mic.start()
        i.runOnMainSync { owner.lifecycle.currentState = androidx.lifecycle.Lifecycle.State.RESUMED; cam.start(true, 0) }
        val seen = java.util.concurrent.CountDownLatch(3); cam.watch { seen.countDown() }; assertTrue("no picture", seen.await(60, java.util.concurrent.TimeUnit.SECONDS)); cam.watch(use = null)
        val f = File(c.cacheDir, "film.mp4"); val done = java.util.concurrent.CountDownLatch(1); var take: Camera.Take? = null; val t0 = System.nanoTime()
        cam.film(f, mic) {}; Thread.sleep(20_000); cam.cut(mic) { take = it; done.countDown() }; done.await(60, java.util.concurrent.TimeUnit.SECONDS)
        i.runOnMainSync { cam.close() }; mic.close(); Thread.sleep(1500)
        assertNull(told); val t = take!!; val x = Probe.info(f.path); Log.i("VK", "film $x, ${t.seconds} s, began ${(t.began - t0) / 1e9} s after it was asked for")
        assertTrue(x.hasVideo && x.hasAudio && t.seconds > 2); assertEquals(t.seconds, x.duration, 3.0)
        f.copyTo(File(dir, "film.mp4"), true)
    }

    @Test fun savingWorks() {
        val p = project(); Edit.cut(p, 4.0); Edit.cut(p, 8.0); Edit.delete(p, p.shots[1].id); p.fx = AudioFx(reverb = .2); p.shots[0].fadeIn = .5
        val out = File(dir, "saved.mp4"); out.delete(); val t0 = System.nanoTime(); val seen = mutableListOf<Double>()
        Export.save(p, SaveOptions("small", start = 1.0, end = 6.0), out, kitchen, painter) { f, _ -> seen += f }
        val i = Probe.info(out.path); Log.i("VK", "saved $i in ${(System.nanoTime() - t0) / 1e9} s, ${out.length()} bytes")
        assertEquals(5.0, i.duration, .08); assertTrue(i.hasAudio); assertEquals(1.0, seen.last(), 0.0); assertEquals(seen, seen.sorted())
        // The saved picture at 3.5 s is the project at 4.5 s, and the saved sound the project's sound.
        val back = draw(Project(out.path).apply { shots[0].end = i.duration }, 3.51, i.width, i.height); val want = draw(p, 4.51, i.width, i.height)
        keep(back, "saved"); keep(want, "wanted"); assertTrue("saved and shown differ by ${off(back, want)}", off(back, want) < 3)
        val a = decoder.get(out.path)!!.mono(16000); val b = Output(kitchen.sound(p, p.length(Probe.info(song.path)))!!, p.fx); val x = Array(2) { FloatArray(b.frames) }; b.read(0, x, b.frames)
        val (by, sure) = Measure.offset(MemPcm(x).mono(16000), a); Log.i("VK", "sound is $by s in, sure $sure"); assertEquals(1.0, by, .03); assertTrue(sure > .8)
        assertTrue(File(dir, "saved.mp4.part").exists().not())
    }

    @Test fun soundDecodes() {
        val s = decoder.get(song.path)!!; val l = Probe.info(song.path).duration; assertEquals(l, s.frames / 48000.0, .1); Log.i("VK", "loudness ${Measure.loudness(s)}"); assertNotNull(Measure.loudness(s))
        val wav = File(dir, "a.m4a"); c.assets.open("example/music.m4a").use { i -> wav.outputStream().use { i.copyTo(it) } }
        assertTrue(decoder.get(wav.path)!!.frames > 48000); assertFalse(Probe.info(wav.path).hasVideo)
        try { val bad = File(dir, "bad.mp4"); bad.writeText("no"); Probe.info(bad.path); fail() } catch (e: MediaProblem) { Log.i("VK", "${e.message}") }
    }

    @Test fun clockFollowsTheSound() {
        val p = Player(); p.use(decoder.get(song.path), AudioFx(), 15.0); p.seek(2.0); assertEquals(2.0, p.position, 0.0); p.play(); val t = System.nanoTime(); Thread.sleep(2500)
        val gone = (System.nanoTime() - t) / 1e9; val at = p.position - 2; Log.i("VK", "after $gone s the clock says $at"); p.pause(); assertTrue(at > gone * .3 && at < gone + .1)
        val q = p.position; Thread.sleep(200); assertEquals(q, p.position, 0.0)
        val silent = Player(); silent.use(null, AudioFx(tempo = 2.0), 15.0); silent.play(); Thread.sleep(500); assertEquals(1.0, silent.position, .25); silent.close()
    }

    private fun lookOf(name: String) = Style().merged(LOOKS.getValue(name).mapValues { (_, v) -> when (v) { is Boolean -> JsonPrimitive(v); is Number -> JsonPrimitive(v); else -> JsonPrimitive("$v") } })
}
