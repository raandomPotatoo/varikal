package app.varikal.audio

import app.varikal.core.AudioFx
import app.varikal.core.Project
import app.varikal.core.Sound
import java.io.File
import java.security.MessageDigest
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** All sound pieces together, worked out as it is read. */
class Mix(pieces: List<Sound>, length: Double, sounds: (Sound) -> Pcm?) : Pcm {
    override val frames = max(1, (length * RATE).roundToInt())

    /** [first] is where in [data] the piece begins; [data] already has the piece's own speed. */
    private class Part(val at: Int, val n: Int, val data: Pcm, val first: Int, val level: Float, val rise: Int, val fall: Int)

    private val parts = pieces.mapNotNull { s ->
        val data = sounds(s) ?: return@mapNotNull null
        fun joins(x: Sound, y: Sound) = x.track == y.track && x.path == y.path && abs(x.stop - y.offset) < 1e-4 && abs(x.end - y.begin) < 1e-4 && x.speed == 1.0 && y.speed == 1.0
        val fast = s.speed != 1.0
        val first = if (fast) 0 else (s.begin * RATE).roundToInt()
        val last = if (fast) data.frames else min(data.frames, (s.end * RATE).roundToInt())
        val n = max(0, last - first)
        // A cut in the middle of a sound wave would click without a very short fade.
        val rise = if (s.fadeIn > 0) s.fadeIn else if (s.begin > 1e-4 && pieces.none { joins(it, s) }) SOFTEN else 0.0
        val fall = if (s.fadeOut > 0) s.fadeOut else if ((fast || last < data.frames - 0.1 * RATE) && pieces.none { joins(s, it) }) SOFTEN else 0.0
        Part((s.offset * RATE).roundToInt(), n, data, first, db(s.gain).toFloat(), min(n, (rise * RATE).roundToInt()), min(n, (fall * RATE).roundToInt()))
    }
    val empty get() = parts.isEmpty()
    private var tmp = Array(2) { FloatArray(4096) }

    @Synchronized
    override fun read(from: Int, out: Array<FloatArray>, at: Int, n: Int) {
        for (c in 0..1) out[c].fill(0f, at, at + n)
        if (tmp[0].size < n) tmp = Array(2) { FloatArray(n) }
        for (p in parts) {
            val a = max(from, max(0, p.at)); val b = min(min(from + n, frames), p.at + p.n)
            if (b <= a) continue
            p.data.read(p.first + a - p.at, tmp, 0, b - a)
            for (i in 0 until b - a) {
                val k = a - p.at + i
                var g = p.level
                if (k < p.rise) g *= k.toFloat() / p.rise
                if (p.n - 1 - k < p.fall) g *= (p.n - 1 - k).toFloat() / p.fall
                val o = at + a - from + i
                out[0][o] += tmp[0][i] * g; out[1][o] += tmp[1][i] * g
            }
        }
    }

    companion object { const val SOFTEN = 0.004 }
}

/** Prepares the slow parts of the sound once and keeps them as files, named after what they were made from. */
class Kitchen(private val folder: File, private val decoded: (String) -> Pcm?) {
    private val open = HashMap<String, FilePcm>()

    private fun name(vararg what: Any): String =
        MessageDigest.getInstance("SHA-1").digest(what.joinToString("|").toByteArray()).joinToString("") { "%02x".format(it) }.take(20)

    @Synchronized
    private fun made(key: String, make: (File) -> FilePcm): FilePcm {
        open[key]?.let { return it }
        val f = File(folder, "$key.f32")
        val done = if (f.exists()) FilePcm(f, true) else make(f)
        f.setLastModified(System.currentTimeMillis())
        open[key] = done
        return done
    }

    /** Cleaning, tempo and pitch: what needs the whole recording. */
    private fun baked(src: Pcm, of: String, fx: AudioFx, step: (Double) -> Unit): Pair<Pcm, String> {
        if (!fx.enabled) return src to of
        var now = src; var id = of
        fun stage(vararg what: Any, make: (Pcm, File) -> FilePcm) { id = name(id, *what); val s = now; now = made(id) { make(s, it) } }
        if (fx.pops > 0) stage("declick", fx.pops) { s, f -> Clean.declick(s, f, fx.pops, step) }
        if (fx.denoise > 0 || fx.deess > 0 || fx.pops > 0) stage("clean", fx.denoise, fx.deess, fx.pops) { s, f -> Clean.clean(s, f, fx.denoise, fx.deess, fx.pops, step) }
        if (abs(fx.tempo - 1) < 1e-6 && fx.pitch == 0.0 && fx.character == 0.0) return now to id
        // Played faster, everything moves up. Moving only the notes back leaves the body of the voice changed.
        val faster = Math.pow(2.0, fx.character / 12)
        stage("stretch", fx.tempo, fx.pitch, fx.character) { s, f ->
            if (fx.character == 0.0) Stretch.run(s, f, fx.tempo, fx.pitch, step)
            else { val mid = File(f.path + ".mid"); try { Stretch.run(Stretch.run(s, mid, faster, fx.character) { step(it / 2) }, f, fx.tempo / faster, fx.pitch - fx.character) { step(0.5 + it / 2) } } finally { mid.delete() } }
        }
        return now to id
    }

    /** The project's sound before the live effects on the whole. Its clock runs at the project's tempo. */
    fun sound(p: Project, length: Double, whole: Boolean = true, step: (Double) -> Unit = {}): Pcm? {
        val ids = StringBuilder()
        val mix = Mix(p.heard(), length) { s -> piece(p, s, ids, step) }
        if (mix.empty) return null
        return if (whole) baked(mix, name("mix", length, ids), p.fx, step).first else mix
    }

    private fun piece(p: Project, s: Sound, ids: StringBuilder, step: (Double) -> Unit): Pcm? {
        val path = p.fileOf(s)
        var pcm = decoded(path) ?: return null
        var id = path + pcm.frames
        val fx = p.trackFx[s.track]?.copy(tempo = 1.0)
        if (fx != null && !fx.neutral) {
            val (soft, key) = baked(pcm, id, fx, step)
            id = name(key, "chain", fx)
            pcm = made(id) { f -> val chain = Chain(fx); PcmWriter(f, true).use { w -> soft.blocks(8192, step) { b, _, n -> chain.run(b, 0, n); w.write(b, 0, n) }; w.finish() } }
        }
        if (s.speed != 1.0) {
            val a = (s.begin * RATE).roundToInt(); val n = max(0, min(pcm.frames, (s.end * RATE).roundToInt()) - a)
            val part = Slice(pcm, a, n)
            id = name(id, a, n, s.speed)
            pcm = made(id) { Stretch.run(part, it, s.speed, 0.0, step) }
        }
        ids.append(id).append(s.offset).append(s.begin).append(s.end).append(s.gain).append(s.fadeIn).append(s.fadeOut).append(';')
        return pcm
    }

    /** Lets go of files that have not been used for a while when they take up more than [most] bytes. */
    @Synchronized
    fun tidy(most: Long = 1_500_000_000) {
        var total = 0L
        for (f in (folder.listFiles() ?: return).sortedByDescending { it.lastModified() }) { total += f.length(); if (total > most && f.name.removeSuffix(".f32") !in open) f.delete() }
    }

    @Synchronized fun forget() = open.clear()
}

class Slice(private val src: Pcm, private val first: Int, override val frames: Int) : Pcm {
    override fun read(from: Int, out: Array<FloatArray>, at: Int, n: Int) {
        val a = max(0, from); val b = min(frames, from + n)
        for (c in 0..1) out[c].fill(0f, at, at + n)
        if (b > a) src.read(first + a, out, at + a - from, b - a)
    }
}

/** What leaves the app: the live effects on top of the prepared sound, at the wanted loudness. */
class Output(private val sound: Pcm, fx: AudioFx, loudness: Double? = null) {
    private val steps = buildList<Effect> {
        add(Chain(fx))
        if (loudness != null) Measure.loudness(sound, Chain(fx))?.let { now ->
            // Lifting a quiet song by a lot would only lift its noise.
            if (abs(now - loudness) >= 0.3) { val g = db(min(12.0, loudness - now)).toFloat()
                add(object : Effect { override fun run(x: Array<FloatArray>, at: Int, n: Int) { for (c in x) for (i in at until at + n) c[i] *= g } }); add(Chain.limiter(-1.5)) }
        }
    }
    val frames get() = sound.frames
    private val top = if (loudness != null) 0.89f else 1f
    fun read(from: Int, out: Array<FloatArray>, n: Int) {
        sound.read(from, out, 0, n)
        for (s in steps) s.run(out, 0, n)
        for (c in out) for (i in 0 until n) c[i] = c[i].coerceIn(-top, top)
    }
}
