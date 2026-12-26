package app.varikal.media

import android.graphics.Bitmap
import android.graphics.Canvas
import android.opengl.GLES30
import android.opengl.Matrix
import app.varikal.core.Curves
import app.varikal.core.Frame
import app.varikal.core.Grade
import app.varikal.core.Project
import app.varikal.core.Shot
import app.varikal.render.CaptionPainter
import java.nio.ByteBuffer
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Puts one finished frame together: the picture in its shape, its colours, and the captions on top.
 * What is seen while editing and what is saved are both drawn here.
 */
class Stage(private val painter: CaptionPainter) {
    private val copyOut by lazy { Shader(COPY, true) }
    private val copy by lazy { Shader(COPY) }
    private val soft by lazy { Shader(SOFT) }
    private val colour by lazy { Shader(COLOUR) }
    private var base: Canvas2? = null
    private val small = arrayOfNulls<Canvas2>(3)
    private val lut by lazy { Gl.texture() }
    private var lutOf: Grade? = null

    // --- where frames come from
    private class Open(val source: FrameSource, val path: String) { var last = 0L; var at = 0.0 }
    private val sources = LinkedHashMap<String, Open>()
    private var clock = 0L
    var problem: String? = null
        private set
    /** What could not be shown: how often, when it is worth another try, and why. */
    private class Fault(val times: Int, val again: Long, val why: String?)
    private val broken = HashMap<String, Fault>()
    /** Whether something that failed will be tried again. */
    val hopes get() = problem != null && broken.values.any { it.times < TRIES }
    private fun failed(path: String, e: MediaProblem) {
        problem = e.message; broken[path] = Fault((broken[path]?.times ?: 0) + 1, System.nanoTime() + 1_000_000_000, e.message)
        sources.entries.filter { it.value.path == path }.forEach { sources.remove(it.key); it.value.source.close() }
    }

    private fun source(p: Project, s: Shot): Open? {
        val path = p.fileOf(s); clock++
        broken[path]?.let { if (it.times >= TRIES || System.nanoTime() < it.again) { problem = it.why; return null } }
        sources[s.id]?.takeIf { it.path == path }?.let { it.last = clock; return it }
        // A clip that was cut from the one before it goes on in the same file, so its reader can go on too.
        val heir = sources.entries.firstOrNull { it.value.path == path && it.value.last < clock - 1 && abs(it.value.at - s.begin) < 0.3 }
        if (heir != null) { sources.remove(heir.key); sources[s.id] = heir.value.also { it.last = clock }; return heir.value }
        while (sources.size >= 3) { val old = sources.entries.minBy { it.value.last }; sources.remove(old.key); old.value.source.close() }
        return try { Open(if (Probe.info(path).image) StillSource(path) else VideoSource(path), path).also { sources[s.id] = it; it.last = clock } }
        catch (e: MediaProblem) { failed(path, e); null }
    }

    /** Opens the next clip a little before it is needed. */
    fun prepare(p: Project, t: Double) {
        val next = p.shots.firstOrNull { it.offset > t && it.offset - t < 1.2 } ?: return
        if (next.id in sources || p.shotAt(t)?.let { p.fileOf(it) == p.fileOf(next) && abs(it.end - next.begin) < 0.05 } == true) return
        source(p, next)?.let { try { it.source.at(next.begin); it.at = next.begin } catch (e: MediaProblem) { failed(it.path, e) } }
    }

    fun forget() { sources.values.forEach { it.source.close() }; sources.clear(); broken.clear(); problem = null }

    // --- drawing
    private fun canvas(w: Int, h: Int, now: Canvas2?): Canvas2 = if (now != null && now.w == w && now.h == h) now else { now?.close(); Canvas2(w, h) }

    /** Draws the project at [t]. [out] makes the target ready, whose size is [w] by [h]. */
    fun draw(p: Project, t: Double, w: Int, h: Int, captions: Boolean = true, frame: Frame = p.frame, now: () -> Double = { t }, out: () -> Unit) {
        GLES30.glDisable(GLES30.GL_BLEND); problem = null
        val s = p.shotAt(t)
        val b = canvas(w, h, base).also { base = it }
        val from = s?.let { one -> source(p, one)?.takeIf { val at = one.source(t).coerceIn(one.begin, max(one.begin, one.end - 0.001)); it.at = at; try { it.source.at(at).also { ok -> if (ok) broken.remove(it.path) } } catch (e: MediaProblem) { failed(it.path, e); false } } }
        if (from != null) shot(from.source, s, Probe.info(from.path).let { it.width to it.height }, frame, b, s.level(t).toFloat())
        else { b.aim(); GLES30.glClearColor(0f, 0f, 0f, 1f); GLES30.glClear(GLES30.GL_COLOR_BUFFER_BIT) }
        out(); GLES30.glViewport(0, 0, w, h)
        finish(b, p.grade, w, h)
        if (captions && p.cues.isNotEmpty()) words(p, now(), w, h)      // a slow phone may have needed a while for the picture
    }

    /** One picture with no project around it, such as the camera's. */
    fun plain(texture: Int, outside: Boolean, pick: FloatArray, size: Pair<Int, Int>, w: Int, h: Int, crop: Boolean = true) {
        val (l, u, r, d) = box(size.first, size.second, w, h, crop, .5)
        GLES30.glViewport(0, 0, w, h); GLES30.glClearColor(0f, 0f, 0f, 1f); GLES30.glClear(GLES30.GL_COLOR_BUFFER_BIT)
        (if (outside) copyOut else copy).also { it.set("light", 1f) }.draw(texture, placed(l, u, r, d, w, h), pick)
    }

    private fun box(sw: Int, sh: Int, w: Int, h: Int, crop: Boolean, pan: Double): DoubleArray {
        val k = if (crop) max(w.toDouble() / sw, h.toDouble() / sh) else min(w.toDouble() / sw, h.toDouble() / sh)
        val l = (w - sw * k) * if (crop) pan else .5; val u = (h - sh * k) * if (crop) pan else .5
        return doubleArrayOf(l, u, l + sw * k, u + sh * k)
    }

    private fun placed(l: Double, u: Double, r: Double, d: Double, w: Int, h: Int): FloatArray {
        val m = FloatArray(16); Matrix.setIdentityM(m, 0)
        Matrix.translateM(m, 0, ((l + r) / w - 1).toFloat(), (1 - (u + d) / h).toFloat(), 0f); Matrix.scaleM(m, 0, ((r - l) / w).toFloat(), ((d - u) / h).toFloat(), 1f)
        return m
    }

    private fun shot(from: FrameSource, s: Shot, size: Pair<Int, Int>, f: Frame, to: Canvas2, level: Float) {
        val pick = turned(from.pick, s.turn, s.mirror); val (sw, sh) = s.turned(size.first, size.second)
        val put = if (from.outside) copyOut else copy
        val w = to.w; val h = to.h; val fits = abs(sw.toDouble() / sh - w.toDouble() / h) < 0.01
        val blur = f.fill == "blur" && !fits
        if (blur) {         // the same picture, tiny and soft, behind it
            val long = 24
            val dims = if (w < h) long to max(2, long * h / w) else max(2, long * w / h) to long
            small[0] = canvas(dims.first * 8, dims.second * 8, small[0]); small[1] = canvas(dims.first * 2, dims.second * 2, small[1]); small[2] = canvas(dims.first, dims.second, small[2])
            val b = box(sw, sh, w, h, true, .5)
            small[0]!!.aim(); put.set("light", 1f); put.draw(from.texture, placed(b[0], b[1], b[2], b[3], w, h), pick)
            for (k in 1..2) { val c = small[k - 1]!!; small[k]!!.aim(); soft.set("step", 1.5f / c.w, 1.5f / c.h); soft.set("light", 1f); soft.draw(c.texture) }
        }
        to.aim(); GLES30.glClearColor(0f, 0f, 0f, 1f); GLES30.glClear(GLES30.GL_COLOR_BUFFER_BIT)
        // Zooming and moving take the whole frame along, sides included.
        val zl = w * (.5 + s.x) - w * s.zoom / 2; val zu = h * (.5 + s.y) - h * s.zoom / 2
        fun zoomed(b: DoubleArray) = placed(zl + b[0] * s.zoom, zu + b[1] * s.zoom, zl + b[2] * s.zoom, zu + b[3] * s.zoom, w, h)
        val crop = f.fill == "crop" || fits
        val b = box(sw, sh, w, h, crop, f.pan)
        if (blur) { val c = small[2]!!; soft.set("step", 1f / c.w, 1f / c.h); soft.set("light", .65f * level); soft.draw(c.texture, zoomed(doubleArrayOf(0.0, 0.0, w.toDouble(), h.toDouble()))) }
        if (crop) {         // zoomed out, what was cut off must not come back
            GLES30.glEnable(GLES30.GL_SCISSOR_TEST)
            GLES30.glScissor(zl.roundToInt(), (h - zu - h * s.zoom).roundToInt(), (w * s.zoom).roundToInt(), (h * s.zoom).roundToInt())
        }
        put.set("light", level); put.draw(from.texture, zoomed(b), pick)
        GLES30.glDisable(GLES30.GL_SCISSOR_TEST)
    }

    private fun finish(b: Canvas2, g: Grade, w: Int, h: Int) {
        if (g.neutral) { copy.set("light", 1f); copy.draw(b.texture); return }
        if (lutOf != g) {
            val c = Curves.channels(g, 1024); val d = ByteBuffer.allocateDirect(4096)
            for (i in 0 until 1024) { for (k in 0..2) d.put((c[k][i] * 255).roundToInt().toByte()); d.put(-1) }
            d.flip(); GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, lut)
            GLES30.glTexImage2D(GLES30.GL_TEXTURE_2D, 0, GLES30.GL_RGBA8, 1024, 1, 0, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, d); lutOf = g
        }
        colour.also("curve", lut)
        colour.set("tone", (1 + g.saturation / 100).toFloat(), (g.sharpness / 100 * 1.4).toFloat(), (g.vignette / 100).toFloat(), (g.vignetteSize / 100 * .85).toFloat())
        colour.set("step", 1f / w, 1f / h); colour.draw(b.texture)
    }

    // --- captions
    private val ink by lazy { Gl.texture() }
    private var sheet: Bitmap? = null
    private var drawn: List<Any>? = null; private var top = 0

    private fun words(p: Project, t: Double, w: Int, h: Int) {
        val scene = painter.scene(p, t, w, h)
        if (scene.isEmpty()) return
        val now: List<Any> = listOf(w, h) + scene.flatMap { listOf<Any>(it.cue.text, it.style, it.state) }
        if (now != drawn) {
            var lo = h.toFloat(); var hi = 0f
            for (s in scene) {
                val r = painter.blockRect(s.cue, s.style, w, h); val em = painter.layout(s.cue, s.style, w, h).em
                val m = em * (.75 + (s.style.outline * 2 + s.style.shadow + s.style.shadowBlur * 3 + s.style.boxPad) / 100).toFloat() + r.height() * .1f
                lo = min(lo, r.top + s.state.down - m); hi = max(hi, r.bottom + s.state.down + m + em * .5f)
            }
            top = lo.toInt().coerceIn(0, h - 1); val tall = (hi.toInt() + 1).coerceIn(top + 1, h) - top
            val b = sheet?.takeIf { it.width == w && it.height >= tall && it.height <= tall * 2 + 64 } ?: Bitmap.createBitmap(w, tall + 32, Bitmap.Config.ARGB_8888).also { sheet?.recycle(); sheet = it }
            b.eraseColor(0)
            val c = Canvas(b); c.translate(0f, -top.toFloat())
            for (s in scene) painter.paint(c, s, w, h)
            Gl.fill(ink, b); drawn = now
        }
        val b = sheet ?: return
        GLES30.glEnable(GLES30.GL_BLEND); GLES30.glBlendFunc(GLES30.GL_ONE, GLES30.GL_ONE_MINUS_SRC_ALPHA)
        copy.set("light", 1f)
        copy.draw(ink, placed(0.0, top.toDouble(), w.toDouble(), top.toDouble() + b.height, w, h), UPSIDE)
        GLES30.glDisable(GLES30.GL_BLEND)
    }

    fun close() { forget(); base?.close(); small.forEach { it?.close() }; sheet?.recycle() }

    private companion object {
        const val TRIES = 3
        val UPSIDE = FloatArray(16).also { Matrix.setIdentityM(it, 0); Matrix.translateM(it, 0, 0f, 1f, 0f); Matrix.scaleM(it, 0, 1f, -1f, 1f) }
        const val COPY = "uniform float light; void main(){ vec4 c=texture(pic,at); ink=vec4(c.rgb*light,c.a); }"
        const val SOFT = "uniform vec2 step; uniform float light; void main(){ vec3 s=vec3(0.); float n=0.; for(int x=-3;x<=3;x++) for(int y=-3;y<=3;y++){ float w=exp(-float(x*x+y*y)/6.); s+=w*texture(pic,at+vec2(x,y)*step).rgb; n+=w; } ink=vec4(s/n*light,1.); }"
        const val COLOUR = """uniform sampler2D curve; uniform vec4 tone; uniform vec2 step;
            void main(){
                vec3 c=texture(pic,at).rgb;
                if(tone.y>0.){ vec3 s=vec3(0.); for(int x=-1;x<=1;x++) for(int y=-1;y<=1;y++) s+=texture(pic,at+vec2(x,y)*step*1.5).rgb; c=clamp(c+tone.y*(c-s/9.),0.,1.); }
                vec3 k=c*(1023./1024.)+.5/1024.;
                c=vec3(texture(curve,vec2(k.r,.5)).r,texture(curve,vec2(k.g,.5)).g,texture(curve,vec2(k.b,.5)).b);
                c=clamp(mix(vec3(dot(c,vec3(.2126,.7152,.0722))),c,tone.x),0.,1.);
                if(tone.z!=0.){ vec2 p=on*2.-1.; float t=clamp((length(p)*.70710678-tone.w)/(1.05-tone.w),0.,1.); t=t*t*(3.-2.*t)*min(1.,abs(tone.z)); c=mix(c,vec3(tone.z<0.?1.:0.),t); }
                ink=vec4(c,1.);
            }"""
    }
}

