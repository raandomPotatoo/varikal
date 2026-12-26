package app.varikal.media

import android.graphics.Bitmap
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLExt
import android.opengl.EGLSurface
import android.opengl.GLES11Ext
import android.opengl.GLES30
import android.opengl.GLUtils
import android.opengl.Matrix
import android.view.Surface
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** The drawing machine: one context that can draw to the screen, to a video encoder or to neither. */
class Gl {
    private val display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
    private val config: EGLConfig
    private val context: android.opengl.EGLContext
    private val idle: EGLSurface

    init {
        val v = IntArray(2)
        if (!EGL14.eglInitialize(display, v, 0, v, 1)) throw MediaProblem("The phone's graphics could not be started.")
        val found = arrayOfNulls<EGLConfig>(1); val n = IntArray(1)
        EGL14.eglChooseConfig(display, intArrayOf(EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
            EGL14.EGL_RENDERABLE_TYPE, EGLExt.EGL_OPENGL_ES3_BIT_KHR, EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT or EGL14.EGL_PBUFFER_BIT, EGLExt.EGL_RECORDABLE_ANDROID, 1, EGL14.EGL_NONE), 0, found, 0, 1, n, 0)
        config = found[0] ?: throw MediaProblem("The phone's graphics could not be started.")
        context = EGL14.eglCreateContext(display, config, EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 3, EGL14.EGL_NONE), 0)
        idle = EGL14.eglCreatePbufferSurface(display, config, intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE), 0)
        use(null)
    }

    fun window(s: Surface): EGLSurface = EGL14.eglCreateWindowSurface(display, config, s, intArrayOf(EGL14.EGL_NONE), 0)
        .also { if (it == EGL14.EGL_NO_SURFACE) throw MediaProblem("The picture could not be shown.") }
    /** The same for a place on screen, which may be gone again by the time it is its turn. Null then; the next one comes with its own call. */
    fun windowOrNull(s: Surface?): EGLSurface? = if (s == null || !s.isValid) null else try { window(s) } catch (_: MediaProblem) { null } catch (_: IllegalArgumentException) { null }
    fun use(s: EGLSurface?) = EGL14.eglMakeCurrent(display, s ?: idle, s ?: idle, context)
    fun show(s: EGLSurface, nanos: Long = -1): Boolean { if (nanos >= 0) EGLExt.eglPresentationTimeANDROID(display, s, nanos); return EGL14.eglSwapBuffers(display, s) }
    fun drop(s: EGLSurface) { use(null); EGL14.eglDestroySurface(display, s) }
    fun size(s: EGLSurface): Pair<Int, Int> { val v = IntArray(2); EGL14.eglQuerySurface(display, s, EGL14.EGL_WIDTH, v, 0); EGL14.eglQuerySurface(display, s, EGL14.EGL_HEIGHT, v, 1); return v[0] to v[1] }

    fun close() {
        EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
        EGL14.eglDestroySurface(display, idle); EGL14.eglDestroyContext(display, context)
    }

    companion object {
        /** A texture; [outside] for pictures that come from a camera or decoder. */
        fun texture(outside: Boolean = false, smooth: Boolean = true): Int {
            val t = IntArray(1); GLES30.glGenTextures(1, t, 0)
            val kind = if (outside) GLES11Ext.GL_TEXTURE_EXTERNAL_OES else GLES30.GL_TEXTURE_2D
            GLES30.glBindTexture(kind, t[0])
            for (k in intArrayOf(GLES30.GL_TEXTURE_MIN_FILTER, GLES30.GL_TEXTURE_MAG_FILTER)) GLES30.glTexParameteri(kind, k, if (smooth) GLES30.GL_LINEAR else GLES30.GL_NEAREST)
            for (k in intArrayOf(GLES30.GL_TEXTURE_WRAP_S, GLES30.GL_TEXTURE_WRAP_T)) GLES30.glTexParameteri(kind, k, GLES30.GL_CLAMP_TO_EDGE)
            return t[0]
        }

        fun fill(texture: Int, b: Bitmap) { GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, texture); GLUtils.texImage2D(GLES30.GL_TEXTURE_2D, 0, b, 0) }
        fun delete(vararg t: Int) = GLES30.glDeleteTextures(t.size, t, 0)
    }
}

/** A picture kept on the graphics chip, to be drawn on and then drawn from. */
class Canvas2(val w: Int, val h: Int) {
    val texture = Gl.texture()
    private val frame = IntArray(1)
    init {
        GLES30.glTexImage2D(GLES30.GL_TEXTURE_2D, 0, GLES30.GL_RGBA8, w, h, 0, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, null)
        GLES30.glGenFramebuffers(1, frame, 0); aim()
        GLES30.glFramebufferTexture2D(GLES30.GL_FRAMEBUFFER, GLES30.GL_COLOR_ATTACHMENT0, GLES30.GL_TEXTURE_2D, texture, 0)
        GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
    }
    fun aim() { GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, frame[0]); GLES30.glViewport(0, 0, w, h) }
    fun close() { Gl.delete(texture); GLES30.glDeleteFramebuffers(1, frame, 0) }

    /** The picture as a bitmap, the right way up. */
    fun bitmap(): Bitmap {
        aim()
        val b = ByteBuffer.allocateDirect(w * h * 4).order(ByteOrder.nativeOrder())
        GLES30.glReadPixels(0, 0, w, h, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, b)
        GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
        val up = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888); up.copyPixelsFromBuffer(b)
        return Bitmap.createBitmap(up, 0, 0, w, h, android.graphics.Matrix().apply { setScale(1f, -1f) }, false)
    }
}

/** A small program for the graphics chip that draws one rectangle. */
class Shader(fragment: String, outside: Boolean = false) {
    private val id: Int
    private val places = HashMap<String, Int>()

    init {
        fun part(kind: Int, text: String): Int {
            val s = GLES30.glCreateShader(kind); GLES30.glShaderSource(s, text); GLES30.glCompileShader(s)
            val ok = IntArray(1); GLES30.glGetShaderiv(s, GLES30.GL_COMPILE_STATUS, ok, 0)
            if (ok[0] == 0) throw MediaProblem("The phone's graphics did not accept a drawing step. " + GLES30.glGetShaderInfoLog(s).take(200))
            return s
        }
        val head = "#version 300 es\n"
        val v = part(GLES30.GL_VERTEX_SHADER, head + "uniform mat4 place; uniform mat4 pick; out vec2 at; out vec2 on;\n" +
            "void main(){ vec2 p=vec2(gl_VertexID&1,gl_VertexID>>1); on=p; gl_Position=place*vec4(p*2.-1.,0.,1.); at=(pick*vec4(p,0.,1.)).xy; }")
        val f = part(GLES30.GL_FRAGMENT_SHADER, head + (if (outside) "#extension GL_OES_EGL_image_external_essl3 : require\n" else "") + "precision highp float; in vec2 at; in vec2 on; out vec4 ink;\n" +
            (if (outside) "uniform samplerExternalOES pic;\n" else "uniform sampler2D pic;\n") + fragment)
        id = GLES30.glCreateProgram(); GLES30.glAttachShader(id, v); GLES30.glAttachShader(id, f); GLES30.glLinkProgram(id)
        val ok = IntArray(1); GLES30.glGetProgramiv(id, GLES30.GL_LINK_STATUS, ok, 0)
        if (ok[0] == 0) throw MediaProblem("The phone's graphics did not accept a drawing step.")
        GLES30.glDeleteShader(v); GLES30.glDeleteShader(f)
    }

    private val kind = if (outside) GLES11Ext.GL_TEXTURE_EXTERNAL_OES else GLES30.GL_TEXTURE_2D
    private fun at(name: String) = places.getOrPut(name) { GLES30.glGetUniformLocation(id, name) }
    fun set(name: String, vararg v: Float) { GLES30.glUseProgram(id); when (v.size) { 1 -> GLES30.glUniform1f(at(name), v[0]); 2 -> GLES30.glUniform2f(at(name), v[0], v[1]); else -> GLES30.glUniform4f(at(name), v[0], v[1], v[2], v[3]) } }
    fun also(name: String, texture: Int) { GLES30.glUseProgram(id); GLES30.glActiveTexture(GLES30.GL_TEXTURE1); GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, texture); GLES30.glUniform1i(at(name), 1); GLES30.glActiveTexture(GLES30.GL_TEXTURE0) }

    fun draw(texture: Int, place: FloatArray = PLAIN, pick: FloatArray = PLAIN) {
        GLES30.glUseProgram(id); GLES30.glActiveTexture(GLES30.GL_TEXTURE0); GLES30.glBindTexture(kind, texture)
        GLES30.glUniform1i(at("pic"), 0); GLES30.glUniformMatrix4fv(at("place"), 1, false, place, 0); GLES30.glUniformMatrix4fv(at("pick"), 1, false, pick, 0)
        GLES30.glDrawArrays(GLES30.GL_TRIANGLE_STRIP, 0, 4)
    }

    companion object { val PLAIN = FloatArray(16).also { Matrix.setIdentityM(it, 0) } }
}
