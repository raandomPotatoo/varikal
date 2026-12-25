package app.varikal

import android.graphics.BitmapFactory
import app.varikal.link.PcLink
import app.varikal.ui.readCode
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.math.abs
import kotlin.random.Random

/** Talks to the PC program's own server. PC_PYTHON is a Python that has the program's requirements. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class LinkTest {
    @Test fun filmsForTheComputer() {
        val python = System.getenv("PC_PYTHON"); assumeTrue("PC_PYTHON is not set", python != null)
        val dir = kotlin.io.path.createTempDirectory("link").toFile()
        val pc = ProcessBuilder(python, "../tools/pc_link.py", dir.path).redirectErrorStream(true).start()
        val out = LinkedBlockingQueue<JsonArray>(); val junk = StringBuilder()
        Thread { pc.inputStream.bufferedReader().forEachLine { l -> try { out += Json.parseToJsonElement(l).jsonArray } catch (_: Exception) { junk.appendLine(l) } } }.start()
        fun said(kind: String): JsonElement { while (true) { val x = out.poll(20, TimeUnit.SECONDS) ?: error("the computer never said $kind: $junk"); if (x[0].jsonPrimitive.content == kind) return x[1] } }
        try {
            val code = said("code").jsonPrimitive.content
            assertEquals(code, readCode(BitmapFactory.decodeFile("$dir/code.png")))

            // Another computer with the same address does not get in: its certificate is not the one in the code.
            val fake = LinkedBlockingQueue<PcLink.Event>(); val other = PcLink(code.dropLast(4) + (if (code.endsWith("AAAA")) "BBBB" else "AAAA")) { fake += it }; other.start()
            assertEquals(PcLink.Event.Lost, fake.poll(10, TimeUnit.SECONDS)); other.close()

            val heard = LinkedBlockingQueue<PcLink.Event>(); val link = PcLink(code) { heard += it }; link.start()
            fun <T> next(kind: Class<T>): T { while (true) { val e = heard.poll(15, TimeUnit.SECONDS) ?: error("nothing came: $junk"); if (kind.isInstance(e)) return kind.cast(e)!! } }
            assertEquals("mazha peyyunnu", next(PcLink.Event.Lyrics::class.java).lines.single().text)
            assertEquals("one", next(PcLink.Event.Film::class.java).take)
            link.filmingNow(); link.peek(ByteArray(900)); assertEquals(900, said("peek").jsonPrimitive.int)
            // Both clocks tell the same moment: a frame of video is the most they may differ here. The sound settles the rest later.
            val theirs = said("now").jsonPrimitive.double; val mine = System.nanoTime(); val apart = link.theirs(mine) - theirs
            assertTrue("$apart", apart in -.04..0.1)
            val roll = next(PcLink.Event.Roll::class.java); assertEquals(2.5, roll.pos, 0.0); assertTrue(abs(link.mine(roll.at) - mine) < 1_000_000_000)
            assertTrue(next(PcLink.Event.Stop::class.java).keep)
            val film = File(dir, "film.bin").apply { writeBytes(Random(4).nextBytes(5_300_001)) }
            assertTrue(link.send("one", film, link.theirs(mine)))
            val take = said("take").jsonObject; assertArrayEquals(film.readBytes(), File(take["path"]!!.jsonPrimitive.content).readBytes()); assertEquals(theirs, take["began"]!!.jsonPrimitive.double, .1)
            film.inputStream().use { link.clip("Paattu ഒന്ന്.mp4", film.length(), it) {} }
            assertArrayEquals(film.readBytes(), File(said("clip").jsonPrimitive.content).readBytes())
            link.close(); assertEquals(0, pc.waitFor())
        } finally { pc.destroy(); dir.deleteRecursively() }
    }
}
