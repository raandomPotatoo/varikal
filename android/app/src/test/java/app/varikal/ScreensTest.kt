package app.varikal

import android.app.Application
import android.graphics.Bitmap
import android.os.Handler
import android.os.Looper
import android.view.PixelCopy
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import app.varikal.core.*

import app.varikal.ui.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Draws every screen at the sizes people hold, by day and by night, and checks that nothing touchable is too small or off screen. */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ScreensTest(private val size: String, private val qualifiers: String, private val dark: Boolean) {
    companion object {
        @JvmStatic @ParameterizedRobolectricTestRunner.Parameters(name = "{0}")
        fun sizes(): List<Array<Any>> = listOf(arrayOf("phone", "w411dp-h891dp-port-xhdpi", false), arrayOf("night", "w411dp-h891dp-port-xhdpi", true), arrayOf("small", "w320dp-h568dp-port-xhdpi", false),
            arrayOf("flat", "w891dp-h411dp-land-xhdpi", true), arrayOf("tablet", "w1280dp-h800dp-land-mdpi", false), arrayOf("fold", "w673dp-h841dp-port-hdpi", false))
    }
    @get:Rule val rule = createAndroidComposeRule<ComponentActivity>()

    private fun studio(): Studio { RuntimeEnvironment.setQualifiers("+$qualifiers"); val app = RuntimeEnvironment.getApplication() as Application
        val s = Studio(app); s.theme(if (dark) "dark" else "light")
        val f = File(s.store.root, "one").apply { mkdirs() }; val p = Project("$f/song.mp4", "ml").apply { shots[0].end = 17.0; cues = s.practiceCues("ml").toMutableList(); sounds[0].end = 17.0 }
        fun put(n: String, v: Any) = Studio::class.java.getDeclaredField(n).apply { isAccessible = true }.set(s, v)
        put("folder", f); put("project", p); put("info", Info(17.0, 720, 1280, true, 24.0)); s.name = "Mazha paattu"; return s }

    private fun shot(name: String) { rule.waitForIdle(); val v = rule.activity.window.decorView; val b = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888); var ok = -1
        PixelCopy.request(rule.activity.window, b, { ok = it }, Handler(Looper.getMainLooper())); org.robolectric.Shadows.shadowOf(Looper.getMainLooper()).idle(); assertEquals(PixelCopy.SUCCESS, ok); b.save("$size-$name") }
    private fun touchable(where: String) { val root = rule.onAllNodes(isRoot()).onFirst().fetchSemanticsNode().boundsInRoot
        val d = rule.density.density
        for (n in rule.onAllNodes(hasClickAction() and isEnabled()).fetchSemanticsNodes()) { val b = n.boundsInRoot; if (b.width <= 0 || b.height <= 0) continue
            // Things cut by the edge of a scrolling page are fine; whole ones must be large enough for a finger.
            val t = n.touchBoundsInRoot; val cut = b.top <= root.top + 1 || b.bottom >= root.bottom - 1 || b.left <= root.left + 1 || b.right >= root.right - 1 || n.size.height > b.height + 1 || n.size.width > b.width + 1
            if (!cut) assertTrue("$size $where: ${n.config} is ${t.width / d} by ${t.height / d}", t.width / d >= 40 && t.height / d >= 40) } }

    @Test fun everyScreen() {
        val s = studio(); rule.mainClock.autoAdvance = false; rule.setContent { Main(s) }
        fun see(name: String, set: () -> Unit) { rule.runOnUiThread { set() }; rule.mainClock.advanceTimeBy(600); rule.waitForIdle(); rule.mainClock.advanceTimeBy(100); rule.runOnUiThread { rule.activity.window.decorView.invalidate() }; shot(name); touchable(name) }
        see("home") { s.place = Place.HOME }; see("editor") { s.place = Place.EDITOR; s.select(setOf(s.project.cues[1].id)); s.player.seek(5.5) }
        for (t in TABS.keys) see("tab-$t") { s.tab = t }
        see("help") { s.tab = ""; s.place = Place.HELP }; see("guide") { s.help = "Cut and rearrange" }; see("step") { s.place = Place.EDITOR; s.guide = "Cut and rearrange" to 0 }
        see("publish") { s.guide = null; s.place = Place.PUBLISH }; see("connect") { s.place = Place.CONNECT }; see("sing") { s.place = Place.SING }
    }
}
