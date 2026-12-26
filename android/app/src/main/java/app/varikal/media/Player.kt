package app.varikal.media

import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioTimestamp
import android.media.AudioTrack
import android.os.Process
import app.varikal.audio.Output
import app.varikal.audio.Pcm
import app.varikal.audio.RATE
import app.varikal.core.AudioFx
import kotlin.math.max
import kotlin.math.min

/** Plays the project's sound. Its clock is what the listener hears, and the picture follows it. */
class Player {
    private class Load(val pcm: Pcm?, val fx: AudioFx, val length: Double)

    @Volatile private var load = Load(null, AudioFx(), 0.0)
    @Volatile private var run: Run? = null
    @Volatile private var rest = 0.0
    @Volatile var loop: ClosedFloatingPointRange<Double>? = null
    @Volatile var device: AudioDeviceInfo? = null
    @Volatile var volume = 1f
        set(v) { field = v; run?.track?.setVolume(v) }
    /** Called on another thread when the end is reached. */
    var ended: () -> Unit = {}
    /** The loudest sample just played, for meters. */
    @Volatile var level = 0f
        private set

    /** The last sound that went out, for the pictures of it. */
    val recent = FloatArray(4096)
    @Volatile private var recentAt = 0
    fun recent(into: FloatArray) { val a = recentAt; for (i in into.indices) into[i] = recent[(a - into.size + i) and 4095] }

    val playing get() = run != null
    val length get() = load.length

    /** The time on the project's clock that is heard right now. */
    val position: Double get() = run?.now()?.coerceIn(0.0, max(load.length, 0.0)) ?: rest

    @Synchronized
    fun use(pcm: Pcm?, fx: AudioFx, length: Double) {
        val on = playing; val at = position; val keeps = pcm === load.pcm && fx.rate == load.fx.rate && length == load.length
        load = Load(pcm, fx, length)
        if (keeps) { run?.output = pcm?.let { Output(it, fx) }; return }      // a turned knob is heard at once, with no break
        if (on) { pause(); seek(at); play() } else rest = min(rest, length)
    }

    @Synchronized
    fun play() {
        if (run != null || load.length <= 0) return
        if (rest >= load.length - 0.05) rest = loop?.start ?: 0.0
        run = Run(load, rest).also { it.start() }
    }

    @Synchronized
    fun pause() { val r = run ?: return; rest = r.now().coerceIn(0.0, load.length); run = null; r.quit() }

    @Synchronized
    fun seek(t: Double) { val on = playing; if (on) pause(); rest = t.coerceIn(0.0, max(0.0, load.length)); if (on) play() }

    fun close() = pause()

    /** The moment, on the phone's clock, when the project's time [at] was or will be heard. Null until it is known. */
    fun heardAt(at: Double): Long? = run?.heardAt(at)

    private inner class Run(val from: Load, val start: Double) : Thread("sound") {
        val rate = from.fx.rate
        @Volatile var output = from.pcm?.let { Output(it, from.fx) }
        @Volatile private var going = true
        @Volatile private var began = 0L
        @Volatile private var written = 0L
        private val stamp = AudioTimestamp()
        val track: AudioTrack? = if (from.pcm == null) null else try { AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_FLOAT).setSampleRate(RATE).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
            .setBufferSizeInBytes(max(AudioTrack.getMinBufferSize(RATE, AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_FLOAT), RATE / 8 * 8))
            .build().also { it.setVolume(volume); device?.let { d -> it.preferredDevice = d } } }
            catch (_: UnsupportedOperationException) { null }          // the phone has no room for more sound: the picture still plays
        private val first = (start / rate * RATE).toInt()

        /** Frames heard since the start. */
        private fun heard(): Double {
            val t = track ?: return (System.nanoTime() - began) * RATE / 1e9
            synchronized(stamp) {
                try {
                    // The stamp says when a sample really left the phone. It takes a moment to become available.
                    if (t.getTimestamp(stamp) && stamp.framePosition > 0 && stamp.nanoTime > began)
                        return min(stamp.framePosition + (System.nanoTime() - stamp.nanoTime) * RATE / 1e9, written.toDouble()).coerceAtLeast(0.0)
                    return (t.playbackHeadPosition.toLong() and 0xffffffffL).toDouble()
                } catch (_: IllegalStateException) { return written.toDouble() }
            }
        }

        fun heardAt(at: Double): Long? {
            val t = track ?: return began + ((at - start) / rate * 1e9).toLong()
            synchronized(stamp) { return try { if (t.getTimestamp(stamp) && stamp.framePosition > RATE / 10 && stamp.nanoTime > began)
                stamp.nanoTime + (((at / rate * RATE - first) - stamp.framePosition) * 1e9 / RATE).toLong() else null } catch (_: IllegalStateException) { null } }
        }

        fun now() = start + (if (began == 0L) 0.0 else heard() / RATE) * rate

        fun quit() { going = false; try { track?.pause(); track?.flush() } catch (_: IllegalStateException) {}; if (currentThread() !== this) join(500) }

        override fun run() {
            Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
            val end = (from.length / rate * RATE).toInt()
            val block = Array(2) { FloatArray(1024) }; val both = FloatArray(2048)
            began = System.nanoTime(); try { track?.play() } catch (_: IllegalStateException) { going = false; synchronized(this@Player) { if (run === this) { run = null; rest = start } }; track?.release(); ended(); return }
            var at = first
            while (going) {
                val stop = loop?.let { min(end, (it.endInclusive / rate * RATE).toInt()) } ?: end
                if (track == null || at >= stop) { if (now() >= stop.toDouble() * rate / RATE - 0.02) { finished(); break }; sleep(8); continue }
                val n = min(1024, stop - at)
                val o = output
                if (o != null) o.read(at, block, n) else block.forEach { it.fill(0f) }
                var top = 0f
                for (i in 0 until n) { both[2 * i] = block[0][i]; both[2 * i + 1] = block[1][i]; top = max(top, max(kotlin.math.abs(block[0][i]), kotlin.math.abs(block[1][i]))) }
                level = top
                for (i in 0 until n) recent[(recentAt + i) and 4095] = (block[0][i] + block[1][i]) / 2
                recentAt = (recentAt + n) and 4095
                var k = 0
                while (going && k < 2 * n) { val w = track.write(both, k, 2 * n - k, AudioTrack.WRITE_BLOCKING); if (w < 0) { going = false; break }; k += w; written += w / 2 }
                at += n
            }
            level = 0f
            track?.release()
        }

        private fun finished() {
            going = false
            val l = loop
            synchronized(this@Player) { if (run === this) { run = null; rest = l?.start ?: from.length } else return }
            if (l != null) play() else ended()
        }
    }
}
