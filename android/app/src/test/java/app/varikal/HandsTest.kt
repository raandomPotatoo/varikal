package app.varikal

import android.app.Application
import android.content.ClipData
import android.content.ClipboardManager
import androidx.activity.ComponentActivity
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.state.ToggleableState
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import app.varikal.core.*
import app.varikal.ui.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Uses the controls the way a person does, and checks that what is on screen answers. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-port-mdpi")
class HandsTest {
    @get:Rule val rule = createAndroidComposeRule<ComponentActivity>()
    private val app get() = RuntimeEnvironment.getApplication() as Application

    private fun studio(words: Boolean = true): Studio { val s = Studio(app); val f = File(s.store.root, "one").apply { mkdirs() }
        val p = Project("$f/song.mp4", "ml").apply { shots[0].end = 17.0; sounds[0].end = 17.0; if (words) cues = s.practiceCues("ml").toMutableList() }
        fun put(n: String, v: Any) = Studio::class.java.getDeclaredField(n).apply { isAccessible = true }.set(s, v)
        put("folder", f); put("project", p); put("info", Info(17.0, 720, 1280, true, 24.0)); s.name = "Mazha paattu"; s.place = Place.EDITOR; return s }
    private fun show(s: Studio) { rule.mainClock.autoAdvance = false; rule.setContent { Main(s) }; beat() }
    private fun beat(ms: Long = 400) { rule.mainClock.advanceTimeBy(ms); org.robolectric.shadows.ShadowLooper.idleMainLooper(); rule.mainClock.advanceTimeBy(100) }
    private fun tab(s: Studio, t: String) { rule.runOnUiThread { s.tab = t }; beat() }
    private fun box() = rule.onNode(hasSetTextAction() and hasContentDescription("Lyrics"))
    private fun SemanticsNodeInteraction.typed() = fetchSemanticsNode().config.getOrNull(SemanticsProperties.EditableText)?.text

    @Test fun lyricsCanBeTyped() { val s = studio(false); show(s); tab(s, "Words")
        box().performClick(); beat(); for (part in listOf("Njan ", "ninne ", "kandu\n", "manassil")) { box().performTextInput(part); beat() }
        assertEquals("Njan ninne kandu\nmanassil", box().typed()); assertEquals("Njan ninne kandu\nmanassil", s.project.lyrics)
        rule.onNodeWithText("Time these lyrics").assertIsEnabled() }

    @Test fun lyricsCanBePasted() { val s = studio(false); show(s); tab(s, "Words")
        app.getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("", "ഞാൻ നിന്നെ കണ്ടു\nരണ്ടാം വരി"))
        box().performClick(); beat(); box().performSemanticsAction(SemanticsActions.PasteText); beat()
        assertEquals("ഞാൻ നിന്നെ കണ്ടു\nരണ്ടാം വരി", box().typed())
        rule.onNodeWithText("English letters").assertIsEnabled().performSemanticsAction(SemanticsActions.OnClick); beat()
        assertTrue(box().typed()!!.none { Romanizer.scriptOf(it.toString()) != null })
        fun press(t: String) { rule.onNodeWithText(t).performSemanticsAction(SemanticsActions.OnClick); beat() }
        press("Clear"); assertEquals("", box().typed()); press("Paste"); assertEquals("ഞാൻ നിന്നെ കണ്ടു\nരണ്ടാം വരി", box().typed()) }

    /** The keyboard takes half of the screen. On no kind of screen may the box being typed in go away with it. */
    private fun keyboard(size: String) { RuntimeEnvironment.setQualifiers("+$size"); val s = studio(false); show(s); tab(s, "Words"); box().performSemanticsAction(SemanticsActions.RequestFocus); beat()
        val v = rule.activity.window.decorView; val high = v.height
        fun ime(px: Int) { rule.runOnUiThread { androidx.core.view.ViewCompat.dispatchApplyWindowInsets(v, androidx.core.view.WindowInsetsCompat.Builder().setInsets(androidx.core.view.WindowInsetsCompat.Type.ime(), androidx.core.graphics.Insets.of(0, 0, 0, px)).setVisible(androidx.core.view.WindowInsetsCompat.Type.ime(), px > 0).build()) }; beat() }
        ime(high * 45 / 100); box().performTextInput("mazha "); beat(); box().performTextInput("peyyunnu"); beat(); assertEquals("mazha peyyunnu", box().typed()); box().assertIsFocused()
        val b = box().fetchSemanticsNode().boundsInRoot; assertTrue("$size: only ${b.height} of the box shows, $b", b.height >= 24 && b.top < high * 55 / 100); ime(0); assertEquals("mazha peyyunnu", box().typed()) }
    @Test fun typingOnAPhone() = keyboard("w411dp-h891dp-port-mdpi")
    @Test fun typingOnASmallPhone() = keyboard("w320dp-h568dp-port-mdpi")
    @Test fun typingOnAFoldable() = keyboard("w673dp-h841dp-port-mdpi")
    @Test fun typingOnATablet() = keyboard("w1280dp-h800dp-land-mdpi")
    @Test fun typingSideways() = keyboard("w891dp-h411dp-land-mdpi")

    /** An edit has to reach the screen from wherever it is made. */
    @Test fun wordsAndTimesCanBeCorrected() { val s = studio(); show(s); val c = s.project.cues[1]; rule.runOnUiThread { s.select(setOf(c.id)); s.tab = "Words" }; beat()
        val start = rule.onAllNodes(hasSetTextAction() and hasContentDescription("Start")); start[0].performSemanticsAction(SemanticsActions.SetText) { it(androidx.compose.ui.text.AnnotatedString("5.1")) }; beat()
        rule.runOnUiThread { s.text(c.id, "puthiya vaakku") }; beat()
        assertTrue(rule.onAllNodesWithText("puthiya", substring = true).fetchSemanticsNodes().isNotEmpty()); rule.runOnUiThread { s.undo() }; beat()
        assertTrue(rule.onAllNodesWithText("puthiya", substring = true).fetchSemanticsNodes().isEmpty()) }

    /** Every switch, choice and slider of every page must show its new value after being used. */
    @Test fun everyControlAnswers() { val s = studio(); show(s); val dead = mutableListOf<String>(); var used = 0
        fun name(n: androidx.compose.ui.semantics.SemanticsNode) = n.config.getOrNull(SemanticsProperties.ContentDescription)?.joinToString() ?: n.config.getOrNull(SemanticsProperties.Text)?.joinToString { it.text } ?: "?"
        for (t in TABS.keys) { tab(s, t)
            val slides = rule.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.SetProgress) and isEnabled()); val n = slides.fetchSemanticsNodes().size
            for (i in 0 until n) { val a = slides[i].fetchSemanticsNode(); val r = a.config[SemanticsProperties.ProgressBarRangeInfo]; val was = a.config[SemanticsProperties.StateDescription]
                val to = if (r.current < (r.range.start + r.range.endInclusive) / 2) r.range.start + (r.range.endInclusive - r.range.start) * .8f else r.range.start + (r.range.endInclusive - r.range.start) * .2f
                a.config[SemanticsActions.SetProgress].action!!.let { f -> rule.runOnUiThread { f(to) } }; beat(150); used++
                val b = slides[i].fetchSemanticsNode(); if (b.config[SemanticsProperties.StateDescription] == was) dead += "$t slider ${name(b)}" }
            val ticks = rule.onAllNodes(isToggleable() and isEnabled()); for (i in 0 until ticks.fetchSemanticsNodes().size) { val a = ticks[i].fetchSemanticsNode(); val was = a.config[SemanticsProperties.ToggleableState]; val called = name(a)
                fun press() { ticks[i].performSemanticsAction(SemanticsActions.OnClick); beat(300) }
                press(); used++; if (ticks[i].fetchSemanticsNode().config[SemanticsProperties.ToggleableState] == was) dead += "$t switch $called"; press() }
            val names = rule.onAllNodes(SemanticsMatcher.expectValue(SemanticsProperties.Role, androidx.compose.ui.semantics.Role.RadioButton) and isEnabled()).fetchSemanticsNodes().map { name(it) }
            for (k in names) { if (k == "Captions (5)" || k == "Selected only" || k.startsWith("Add lyrics") || k.startsWith("Captions")) continue
                val all = rule.onAllNodes(hasContentDescriptionExactly(k) and SemanticsMatcher.expectValue(SemanticsProperties.Role, androidx.compose.ui.semantics.Role.RadioButton)); if (all.fetchSemanticsNodes().isEmpty()) continue
                all[0].performSemanticsAction(SemanticsActions.OnClick); beat(300); used++; if (all[0].fetchSemanticsNode().config[SemanticsProperties.Selected] != true) dead += "$t choice $k" }
        }
        println("used $used controls; dead: $dead"); assertTrue("These did not answer: $dead", dead.isEmpty()); assertTrue(used > 70) }

    /** Presses every button there is, each from a fresh project, and expects no crash and no error message. This test has no video decoder, so the practice song cannot open here. */
    @Test fun everyButtonCanBePressed() { val s = studio(); show(s); val pressed = mutableListOf<String>(); val bad = mutableListOf<String>()
        fun put(n: String, v: Any?) = Studio::class.java.getDeclaredField(n).apply { isAccessible = true }.set(s, v)
        val f = s.folder!!; val whole = s.project.toJson(); val clickable = SemanticsMatcher.keyIsDefined(SemanticsActions.OnClick) and isEnabled()
        fun name(n: androidx.compose.ui.semantics.SemanticsNode) = (n.config.getOrNull(SemanticsProperties.ContentDescription)?.joinToString() ?: "") + (n.config.getOrNull(SemanticsProperties.Text)?.joinToString { it.text } ?: "")
        fun fresh(set: () -> Unit) { rule.runOnUiThread { s.tapDone(); f.mkdirs(); put("folder", f); put("project", Project.fromJson(whole)); put("info", Info(17.0, 720, 1280, true, 24.0)); s.trouble = null; s.question = null; s.guide = null; s.help = ""; s.tab = ""; s.choose(""); s.select(emptySet()); s.place = Place.HOME }; beat(250); rule.runOnUiThread { set() }; beat(350) }
        val screens = LinkedHashMap<String, () -> Unit>(); screens["home"] = {}
        screens["editor"] = { s.place = Place.EDITOR }; screens["caption"] = { s.place = Place.EDITOR; s.select(setOf(s.project.cues[1].id)); s.player.seek(5.5) }; screens["clip"] = { s.place = Place.EDITOR; s.choose(s.project.shots[0].id); s.player.seek(5.5) }
        for (t in TABS.keys) screens[t] = { s.place = Place.EDITOR; s.tab = t }
        screens["sing"] = { s.place = Place.SING }; screens["publish"] = { s.place = Place.PUBLISH }; screens["help"] = { s.place = Place.HELP }; screens["guide"] = { s.help = "Cut and rearrange"; s.place = Place.HELP }; screens["connect"] = { s.place = Place.CONNECT }
        val only = System.getProperty("part")
        for ((where, set) in screens) { if (only != null && (screens.keys.indexOf(where) % 3).toString() != only) continue; fresh(set); val n = rule.onAllNodes(clickable).fetchSemanticsNodes().size
            for (k in 0 until n) { fresh(set); val all = rule.onAllNodes(clickable).fetchSemanticsNodes(); val node = all.getOrNull(k) ?: continue; val what = "$where: ${name(node)}"
                try { rule.runOnUiThread { node.config[SemanticsActions.OnClick].action?.invoke() }; beat(300) } catch (e: Throwable) { bad += "$what -> $e"; if (e is AssertionError) throw e }
                s.trouble?.takeIf { "not a video or sound this phone" !in it }?.let { bad += "$what -> says: $it" }; pressed += what } }
        println("pressed ${pressed.size}: ${pressed.map { it.take(40) }}"); println("BAD: ${bad.joinToString("\n")}"); assertTrue(bad.joinToString("\n"), bad.isEmpty()) }
}
