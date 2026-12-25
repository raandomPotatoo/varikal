package app.varikal

import app.varikal.core.*
import app.varikal.speech.Align
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test
import kotlin.math.abs

/** Holds the Kotlin core against what the PC program answers (tools/golden.py). */
class CoreTest {
    private fun golden(name: String) = JSON.parseToJsonElement(javaClass.getResource("/golden/$name.json")!!.readText())
    private val JsonElement.a get() = jsonArray
    private val JsonElement.o get() = jsonObject
    private val JsonElement.s get() = jsonPrimitive.content
    private val JsonElement.d get() = jsonPrimitive.double
    private val JsonElement.i get() = jsonPrimitive.int
    private val JsonElement.b get() = jsonPrimitive.boolean

    /** The same numbers, give or take the last digits, and the same everything else. */
    private fun same(where: String, want: JsonElement, got: JsonElement, off: Double = 2e-5) {
        when (want) {
            is JsonArray -> { assertEquals("$where: length\n$want\n$got", want.size, got.a.size); want.forEachIndexed { i, x -> same("$where/$i", x, got.a[i], off) } }
            is JsonObject -> want.forEach { (k, x) -> same("$where/$k", x, got.o[k]!!, off) }
            is JsonPrimitive -> { val x = want.doubleOrNull
                if (x != null && !want.isString) assertTrue("$where: wanted $want, got $got", abs(x - got.d) <= off) else assertEquals(where, want.content, got.s) }
        }
    }

    private fun shape(p: Project) = buildJsonObject {
        val links = HashMap<String, Int>()
        putJsonArray("pieces") { for (x in p.pieces) addJsonArray { add(x is Shot); add(x.path); add(x.offset); add(x.begin); add(x.end); add(x.fadeIn); add(x.fadeOut); add(x.speed)
            add(if (x.link.isEmpty()) -1 else links.getOrPut(x.link) { links.size }) } }
        putJsonArray("cues") { for (c in p.cues) addJsonArray { add(c.start); add(c.end); addJsonArray { for (w in c.words) addJsonArray { add(w.text); add(w.start); add(w.end); add(w.br) } } } }
        put("linked", p.linked)
    }

    private fun flat(cues: List<Cue>) = buildJsonArray { for (c in cues) addJsonArray { add(c.start); add(c.end)
        addJsonArray { for (w in c.words) addJsonArray { add(w.text); add(w.start); add(w.end); add(w.br); add(w.native) } } } }

    @Test fun editsMatch() {
        val long = { x: Piece -> if (x.path == "song.wav") 30.0 else 20.0 }
        golden("edits").a.forEachIndexed { n, run ->
            val p = Project.fromJson(run.o["start"].toString())
            run.o["steps"]!!.a.forEachIndexed { k, e ->
                val one = p.pieces[e.o["i"]!!.i]; val t = e.o["t"]!!.d; val side = e.o["side"]!!.s; val x = e.o["x"]!!.d
                val cue = p.cues.getOrNull(e.o["c"]!!.i)
                when (val kind = e.o["kind"]!!.s) {
                    "cut" -> Edit.cut(p, t); "cutone" -> Edit.cut(p, t, one.id)
                    "delete" -> Edit.delete(p, one.id); "gapdelete" -> Edit.delete(p, one.id, false)
                    "trim" -> Edit.trimTo(p, one.id, t, side); "stretch" -> Edit.stretch(p, one.id, side, t, long)
                    "reorder" -> Edit.seams(p, one.id).let { if (it.isNotEmpty()) Edit.reorder(p, one.id, it[x.toInt()]) }
                    "speed" -> Edit.setSpeed(p, one.id, x); "duplicate" -> Edit.duplicate(p, one.id)
                    "insert" -> Edit.insert(p, listOf(Shot("n.mp4", end = 3.0), Sound("n.mp4", end = 3.0, lane = "original")), t)
                    "over" -> if (p.shots.isNotEmpty()) Edit.layOver(p, Shot("o.mp4", t, end = 4.0))
                    "gaps" -> Edit.closeGaps(p); "remove" -> Edit.remove(p, t, x); "keep" -> Edit.keepOnly(p, t, x)
                    "link" -> p.linked = !p.linked
                    "pushend" -> cue?.let { Edit.pushEnd(p, it.id, side, t, 40.0) }
                    "pushmove" -> cue?.let { Edit.pushMove(p, setOf(it.id), t - 11, 40.0) }
                    "pushword" -> cue?.let { Edit.pushWord(p, it.id, it.words.size - 1, side, t, 40.0) }
                    else -> fail(kind)
                }
                same("run $n step $k ${e.o["kind"]} i=${e.o["i"]} t=$t x=$x $side", e.o["after"]!!, shape(p), 5e-5)
            }
        }
    }

    @Test fun lettersMatch() {
        val g = golden("text").o
        val wrong = g["roman"]!!.o.filter { (w, r) -> Romanizer.word(w) != r.s }.map { (w, r) -> "$w: ${r.s} / ${Romanizer.word(w)}" }
        assertTrue("$wrong", wrong.isEmpty())
        for (x in g["lines"]!!.a) assertEquals(x.a[1].a.map { l -> l.a.map { it.s } }, Align.lyricLines(x.a[0].s))
    }

    @Test fun lyricFilesMatch() {
        val g = golden("files").o
        val cues = g["cues"]!!.a.map { JSON.decodeFromJsonElement(Cue.serializer(), it) }
        assertEquals(g["dump"]!!.s, LyricFile.dump(cues, "Malayalam"))
        assertEquals(g["srt"]!!.s, LyricFile.dumpSrt(cues)); assertEquals(g["lrc"]!!.s, LyricFile.dumpLrc(cues))
        same("own", g["own"]!!, flat(LyricFile.parse(g["dump"]!!.s))); same("messy", g["messy_is"]!!, flat(LyricFile.parse(g["messy"]!!.s)))
        same("srt", g["srt_is"]!!, flat(LyricFile.parseSrt(g["srt"]!!.s))); same("lrc", g["lrc_is"]!!, flat(LyricFile.parseLrc(g["lrc"]!!.s)))
        same("plain", g["plain_is"]!!, flat(LyricFile.parseLrc(g["plain"]!!.s)))
        try { LyricFile.parse("hello"); fail() } catch (_: LyricFile.Problem) {}
    }

    @Test fun captionTextMatches() = golden("texts").a.forEachIndexed { n, x ->
        val c = JSON.decodeFromJsonElement(Cue.serializer(), x.a[0]); c.setText(x.a[1].s); same("text $n “${x.a[1].s}”", x.a[2], flat(listOf(c))) }

    @Test fun captionsAreGroupedTheSame() = golden("segments").a.forEachIndexed { n, x ->
        val words = x.a[0].a.map { JSON.decodeFromJsonElement(Word.serializer(), it) }
        same("group $n", x.a[2], flat(Segment.build(words, 6, 30, x.a[1].a.map { it.i }.toSet()))) }

    @Test fun coloursMatch() = golden("curves").a.forEachIndexed { n, x ->
        val got = Curves.channels(JSON.decodeFromJsonElement(Grade.serializer(), x.a[0]), 33)
        same("curve $n", x.a[1], buildJsonArray { got.forEach { c -> addJsonArray { c.forEach { add(it) } } } }, 1e-6) }

    @Test fun shapesMatch() { for (x in golden("frames").a) assertEquals(x.a[3].a[0].i to x.a[3].a[1].i, Frame(x.a[0].s).size(x.a[1].i, x.a[2].i)) }

    @Test fun alignmentMatches() = golden("viterbi").a.forEachIndexed { n, e ->
        val logp = e.o["logp"]!!.a.map { r -> FloatArray(r.a.size) { r.a[it].d.toFloat() } }.toTypedArray()
        val got = Align.viterbi(logp, e.o["lines"]!!.a.map { l -> l.a.map { w -> w.a.map { it.i } } }, e.o["partial"]!!.b, e.o["free"]!!.b)
        e.o["out"]!!.a.zip(got) { l, g -> l.a.zip(g) { x, y -> if (x is JsonNull) assertNull("case $n", y) else { assertEquals("case $n", x.a[0].i to x.a[1].i, y!!.a to y.b); assertEquals(x.a[2].d, y.conf, 1e-5) } } }
    }

    @Test fun heldNotesMatch() {
        val g = golden("hold").o
        val voice = g["voice"]!!.a.let { v -> FloatArray(v.size) { v[it].jsonPrimitive.float } }
        val words = listOf(Word("a", .1, .4), Word("b", 2.1, 2.3), Word("c", 3.9, 4.0))
        Align.holdNotes(words, voice)
        same("held", g["out"]!!, buildJsonArray { words.forEach { addJsonArray { add(it.start); add(it.end) } } })
        val rough = Align.roughTimes(voice, listOf(listOf("aa" to "", "bbb" to ""), listOf("c" to ""))).first
        same("rough", g["rough"]!!, buildJsonArray { rough.forEach { addJsonArray { add(it.start); add(it.end) } } })
    }

    @Test fun projectsSurviveSaving() {
        val p = Project("v.mp4", "ta"); p.trackFx = mapOf("a" to AudioFx(pitch = 2.0)); p.cues += Cue.of(listOf(Word("a", 1.0, 2.0)))
        assertEquals(p.toJson(), Project.fromJson(p.toJson()).toJson())
        assertEquals("Anton", Style().merged(mapOf("font" to JsonPrimitive("Anton"), "nonsense" to JsonPrimitive(1))).font)
        assertEquals(400, Style().merged(mapOf("weight" to JsonPrimitive(400.0))).weight)
    }
}
