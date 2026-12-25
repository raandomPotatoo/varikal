package app.varikal

import android.graphics.Bitmap
import android.graphics.Canvas
import app.varikal.core.*
import app.varikal.render.*
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.File

fun shots() = File(System.getProperty("shots") ?: "build/shots").apply { mkdirs() }
fun Bitmap.save(name: String) = File(shots(), "$name.png").outputStream().use { compress(Bitmap.CompressFormat.PNG, 100, it) }
fun lookOf(name: String) = Style().merged(LOOKS.getValue(name).mapValues { (_, v) -> when (v) { is Boolean -> JsonPrimitive(v); is Number -> JsonPrimitive(v); else -> JsonPrimitive("$v") } })

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class CaptionTest {
    private val app = RuntimeEnvironment.getApplication()
    private fun song() = Project("v").apply { cues = mutableListOf("Malare ninne kaanaathirunnaal", "mizhikal nirayum", "enne maranno nee poove", "oru vaakku mindaathe").mapIndexed { i, s ->
        val w = s.split(" "); Cue.of(w.mapIndexed { k, x -> Word(x, 1 + i * 3 + k * .8, 1.75 + i * 3 + k * .8) }) }.toMutableList() }

    @Test fun everyLookDraws() {
        val painter = CaptionPainter(Fonts(app.assets, File("none"))); val names = LOOKS.keys.toList()
        val w = 540; val h = 480; val sheet = Bitmap.createBitmap(w * 4, h * ((names.size + 3) / 4), Bitmap.Config.ARGB_8888); val c = Canvas(sheet); c.drawColor(0xFF4E7A8C.toInt())
        names.forEachIndexed { n, name ->
            val p = song().apply { style = lookOf(name).copy(y = .5) }
            val one = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888); val shown = painter.scene(p, 5.2, w, h); assertTrue(shown.isNotEmpty())
            shown.forEach { painter.paint(Canvas(one), it, w, h) }
            var inked = 0; for (y in 0 until h step 4) for (x in 0 until w step 4) if (one.getPixel(x, y) ushr 24 > 100) inked++
            assertTrue("$name drew $inked", inked > 40)
            c.drawBitmap(one, (n % 4 * w).toFloat(), (n / 4 * h).toFloat(), null)
        }
        sheet.save("looks")
    }

    @Test fun fontsAreRealAndWeightsDiffer() {
        val f = Fonts(app.assets, File("none"))
        val wide = f.names.associateWith { n -> android.graphics.Paint().apply { typeface = f.face(n, 700, false); textSize = 100f }.measureText("Malare ninne") }
        assertTrue("$wide", wide.values.toSet().size > 9)
        fun m(w: Int) = android.graphics.Paint().apply { typeface = f.face("Montserrat", w, false); textSize = 100f }.measureText("Malare")
        assertNotEquals(m(300), m(900))
    }

    @Test fun scrollMovesOneLineAtATime() {
        val cues = song().cues
        assertEquals(0.0, CaptionPainter.scrollAt(cues, 1.5).first, 0.0); assertEquals(1.0, CaptionPainter.scrollAt(cues, 4.0).first, 0.0)
        assertEquals(0.0, CaptionPainter.scrollAt(cues, -3.0).second, 0.0); assertEquals(3.0, CaptionPainter.scrollAt(cues, 11.0).first, 0.0)
    }
}
