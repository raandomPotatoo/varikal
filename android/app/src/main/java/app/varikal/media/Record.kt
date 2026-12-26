package app.varikal.media

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTimestamp
import android.media.MediaRecorder
import android.os.Process
import app.varikal.audio.RATE
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** Listens to the microphone, and writes what it hears to a WAV file while [keep] is on. */
@SuppressLint("MissingPermission")      // whoever starts it has asked
class Microphone(context: Context, device: AudioDeviceInfo?) : Thread("microphone") {
    private val sound = context.getSystemService(AudioManager::class.java)
    // Without the phone's own processing, which is made for calls and ruins singing.
    private val source = if (sound.getProperty(AudioManager.PROPERTY_SUPPORT_AUDIO_SOURCE_UNPROCESSED) == "true") MediaRecorder.AudioSource.UNPROCESSED else MediaRecorder.AudioSource.VOICE_RECOGNITION
    private val record = AudioRecord.Builder().setAudioSource(source)
        .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(RATE).setChannelMask(AudioFormat.CHANNEL_IN_MONO).build())
        .setBufferSizeInBytes(max(AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), RATE * 4)).build()       // two seconds
        .also { r -> device?.let { r.preferredDevice = it } }
    @Volatile var level = 0f; private set
    @Volatile var top = 0f
    @Volatile private var going = true
    @Volatile private var file: RandomAccessFile? = null
    @Volatile private var bytes = 0L
    @Volatile private var taps: ((ShortArray, Int, Long) -> Unit)? = null
    /** When the first kept sample was heard, on the phone's clock. */
    @Volatile var began = 0L; private set
    val works get() = record.state == AudioRecord.STATE_INITIALIZED
    private val lock = Any()

    /** Gives each block to [use] with the time of its first sample. */
    fun listen(use: ((ShortArray, Int, Long) -> Unit)?) { taps = use }

    override fun run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
        if (!works) return
        try { listenOn() } catch (e: Exception) { android.util.Log.w("Varikal", "microphone", e); failed = true }       // taken by another app, or the storage is full
        try { record.stop() } catch (_: IllegalStateException) {}
        record.release()
    }

    /** Set when the microphone stopped by itself. */
    @Volatile var failed = false; private set

    private fun listenOn() {
        record.startRecording()
        val block = ShortArray(960); val out = ByteBuffer.allocate(1920).order(ByteOrder.LITTLE_ENDIAN); val stamp = AudioTimestamp(); var read = 0L; val calm = ByteArray(9600); var next = 0L
        while (going) {
            val asked = System.nanoTime(); val n = record.read(block, 0, block.size); val now = System.nanoTime()
            if (n <= 0) { if (n < 0) break else continue }
            var at = if (record.getTimestamp(stamp, AudioTimestamp.TIMEBASE_MONOTONIC) == AudioRecord.SUCCESS && stamp.framePosition > 0) stamp.nanoTime + (read - stamp.framePosition) * 1_000_000_000 / RATE
                else System.nanoTime() - n * 1_000_000_000L / RATE
            // A busy phone can drop sound. When the buffer was just empty, this block must be from now: if its time says
            // otherwise, the difference was lost.
            val fresh = now - n * 1_000_000_000L / RATE
            if (now - asked > 3_000_000 && fresh - at > 150_000_000) { read += (fresh - at) * RATE / 1_000_000_000; at = fresh }
            val lost = if (next == 0L) 0L else at - next; next = at + n * 1_000_000_000L / RATE
            read += n
            var peak = 0; for (i in 0 until n) peak = max(peak, abs(block[i].toInt()))
            level = peak / 32768f; top = max(top, level)
            taps?.invoke(block, n, at)
            synchronized(lock) { file?.let { f -> if (bytes == 0L) began = at
                else if (lost > 50_000_000) { var k = lost * RATE / 1_000_000_000 * 2; bytes += k; while (k > 0) { val m = min(k, calm.size.toLong()).toInt(); f.write(calm, 0, m); k -= m } }       // silence, so that the rest stays in time
                out.clear(); for (i in 0 until n) out.putShort(block[i]); f.write(out.array(), 0, 2 * n); bytes += 2 * n } }
        }
    }

    fun keep(to: File) = synchronized(lock) { bytes = 0; top = 0f; file = RandomAccessFile(to, "rw").apply { setLength(0); write(ByteArray(44)) } }

    /** Ends the file. Returns its length in seconds. */
    fun done(): Double = synchronized(lock) {
        val f = file ?: return 0.0; file = null
        val b = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray()).putInt((36 + bytes).toInt()).put("WAVEfmt ".toByteArray()).putInt(16).putShort(1).putShort(1).putInt(RATE).putInt(RATE * 2).putShort(2).putShort(16).put("data".toByteArray()).putInt(bytes.toInt())
        try { f.use { it.seek(0); it.write(b.array()) } } catch (_: java.io.IOException) { return 0.0 }
        return bytes / 2.0 / RATE
    }

    fun close() { going = false; done(); if (isAlive) join(500) }

    companion object {
        fun inputs(c: Context): List<AudioDeviceInfo> = c.getSystemService(AudioManager::class.java).getDevices(AudioManager.GET_DEVICES_INPUTS).filter { it.type in setOf(AudioDeviceInfo.TYPE_BUILTIN_MIC, AudioDeviceInfo.TYPE_WIRED_HEADSET, AudioDeviceInfo.TYPE_USB_DEVICE, AudioDeviceInfo.TYPE_USB_HEADSET) }.distinctBy { it.type }
        fun outputs(c: Context): List<AudioDeviceInfo> = c.getSystemService(AudioManager::class.java).getDevices(AudioManager.GET_DEVICES_OUTPUTS).filter { name(it).isNotEmpty() }.distinctBy { it.type }
        fun name(d: AudioDeviceInfo): String = when (d.type) {
            AudioDeviceInfo.TYPE_BUILTIN_MIC -> "Phone microphone"; AudioDeviceInfo.TYPE_BUILTIN_SPEAKER -> "Phone speaker"
            AudioDeviceInfo.TYPE_WIRED_HEADSET, AudioDeviceInfo.TYPE_WIRED_HEADPHONES -> "Wired headset"
            AudioDeviceInfo.TYPE_USB_HEADSET, AudioDeviceInfo.TYPE_USB_DEVICE -> "USB: ${d.productName}"
            AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, AudioDeviceInfo.TYPE_BLE_HEADSET -> "Bluetooth: ${d.productName}"
            else -> ""
        }
        /** Whether the microphone would hear the music as well. */
        fun open(d: AudioDeviceInfo?, c: Context) = if (d != null) d.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER else outputs(c).none { it.type != AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
        fun wireless(d: AudioDeviceInfo?, c: Context) = (d ?: outputs(c).firstOrNull { it.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP || it.type == AudioDeviceInfo.TYPE_BLE_HEADSET })?.type in setOf(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, AudioDeviceInfo.TYPE_BLE_HEADSET)
    }
}
