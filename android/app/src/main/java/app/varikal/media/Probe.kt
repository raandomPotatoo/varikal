package app.varikal.media

import android.graphics.BitmapFactory
import android.media.MediaCodecList
import android.media.MediaExtractor
import android.media.MediaFormat
import app.varikal.core.Info
import java.io.File
import java.io.IOException

/** Something went wrong with a file, said so that the person can act on it. */
class MediaProblem(message: String, cause: Throwable? = null) : Exception(message, cause)

internal fun MediaFormat.int(key: String, other: Int = 0) = if (containsKey(key)) try { getInteger(key) } catch (_: ClassCastException) { getFloat(key).toInt() } else other
internal val MediaFormat.mime get() = getString(MediaFormat.KEY_MIME) ?: ""

internal fun MediaExtractor.track(kind: String): Int = (0 until trackCount).firstOrNull { getTrackFormat(it).mime.startsWith("$kind/") } ?: -1

object Probe {
    private val known = HashMap<Pair<String, Long>, Info>()

    /** What is in a file. Read once for as long as the file does not change. */
    @Synchronized
    fun info(path: String): Info {
        val f = File(path)
        if (!f.exists()) throw MediaProblem("${f.name} is no longer on this phone.")
        return known.getOrPut(path to f.lastModified()) { read(f) }
    }

    fun infoOrNull(path: String): Info? = try { info(path) } catch (_: MediaProblem) { null }

    private fun read(f: File): Info {
        if (f.extension == "s16") return Info(f.length() / 4.0 / app.varikal.audio.RATE)       // sound this app has made itself
        val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        if (f.extension.lowercase() in setOf("jpg", "jpeg", "png", "webp", "heic")) {
            BitmapFactory.decodeFile(f.path, o)
            if (o.outWidth > 0) {
                val turn = android.media.ExifInterface(f.path).getAttributeInt(android.media.ExifInterface.TAG_ORIENTATION, 1).let { when (it) { 6 -> 90; 3 -> 180; 8 -> 270; else -> 0 } }
                return Info(5.0, if (turn % 180 == 0) o.outWidth else o.outHeight, if (turn % 180 == 0) o.outHeight else o.outWidth, hasAudio = false, rotation = turn, image = true)
            }
        }
        val x = MediaExtractor()
        try {
            try { x.setDataSource(f.path) } catch (e: IOException) { throw MediaProblem("${f.name} is not a video or sound this phone can open.", e) }
            val v = x.track("video").takeIf { it >= 0 }?.let { x.getTrackFormat(it) }; val a = x.track("audio").takeIf { it >= 0 }?.let { x.getTrackFormat(it) }
            if (v == null && a == null) throw MediaProblem("${f.name} is not a video or sound this phone can open.")
            fun long(m: MediaFormat?) = if (m != null && m.containsKey(MediaFormat.KEY_DURATION)) m.getLong(MediaFormat.KEY_DURATION) / 1e6 else 0.0
            if (v == null) return Info(long(a))
            val turn = v.int(MediaFormat.KEY_ROTATION)
            // What is shown can be smaller than what is stored.
            val w = if (v.containsKey("crop-right")) v.int("crop-right") - v.int("crop-left") + 1 else v.int(MediaFormat.KEY_WIDTH)
            val h = if (v.containsKey("crop-bottom")) v.int("crop-bottom") - v.int("crop-top") + 1 else v.int(MediaFormat.KEY_HEIGHT)
            return Info(long(v).takeIf { it > 0 } ?: long(a), if (turn % 180 == 0) w else h, if (turn % 180 == 0) h else w, a != null,
                rate(x, v, long(v)), turn, v.int(MediaFormat.KEY_BIT_RATE))
        } finally { x.release() }
    }

    /** Frames a second, counted when the file does not say. Phones record at an uneven pace. */
    private fun rate(x: MediaExtractor, v: MediaFormat, long: Double): Double {
        val said = v.int(MediaFormat.KEY_FRAME_RATE)
        if (said in 5..240) return said.toDouble()
        x.selectTrack(x.track("video"))
        var n = 0; var first = -1L; var last = 0L
        while (n < 120 && x.sampleTime >= 0) { if (first < 0) first = x.sampleTime; last = maxOf(last, x.sampleTime); n++; if (!x.advance()) break }
        return if (n > 2 && last > first) ((n - 1) * 1e6 / (last - first)).coerceIn(5.0, 240.0) else if (long > 0) 30.0 else 30.0
    }

    /** Whether some part of this phone can open the format. */
    fun playable(f: MediaFormat) = MediaCodecList(MediaCodecList.REGULAR_CODECS).findDecoderForFormat(f) != null
}
