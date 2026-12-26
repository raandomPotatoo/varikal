package app.varikal.link

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import app.varikal.core.JSON
import app.varikal.core.Cue
import app.varikal.core.Word
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.Base64
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

/**
 * The phone's side of the conversation with Varikal on a computer, over Wi-Fi or a USB cable.
 *
 * The code on the computer's screen holds the address, a secret, and the fingerprint of the computer's own
 * certificate. Only a computer with exactly that certificate is talked to, so nobody in between can listen.
 */
class PcLink(code: String, private val say: (Event) -> Unit) {
    sealed class Event {
        data class State(val text: String) : Event()
        data class Lyrics(val lines: List<Cue>) : Event()
        data class Film(val take: String, val at: Double) : Event()
        data class Roll(val pos: Double, val at: Double) : Event()
        data class Stop(val keep: Boolean) : Event()
        data class Sending(val share: Double) : Event()
        object Lost : Event()
        object Bye : Event()
    }

    private val base: String; private val print: String
    private val ssl: SSLContext
    @Volatile private var going = true
    @Volatile private var shift = 0.0; private var best = 1e9
    private var threads = listOf<Thread>()

    init {
        val c = parse(code) ?: throw IllegalArgumentException("This is not a code from Varikal's phone camera.")
        base = c.first; print = c.second
        val trust = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, how: String) = throw CertificateException()
            override fun checkServerTrusted(chain: Array<X509Certificate>, how: String) {
                if (chain.isEmpty() || !MessageDigest.isEqual(fingerprint(chain[0].encoded).toByteArray(), print.toByteArray())) throw CertificateException("Another computer answered.")
            }
            override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
        }
        ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }
    }

    /** The computer's clock, in its own seconds, for a moment on this phone's clock. */
    fun theirs(nanos: Long) = nanos / 1e9 + shift
    fun mine(theirs: Double) = ((theirs - shift) * 1e9).toLong()

    private fun open(path: String, wait: Int = 8000): HttpURLConnection = (URL(base + path).openConnection() as HttpURLConnection).apply {
        if (this is HttpsURLConnection) { sslSocketFactory = ssl.socketFactory; setHostnameVerifier { _, _ -> true } }     // the exact certificate has been checked, which says more than a name
        connectTimeout = 4000; readTimeout = wait; useCaches = false
    }

    private fun get(path: String): JsonObject { val c = open(path); if (c.responseCode != 200) { c.errorStream?.close(); throw IOException("${c.responseCode}") }; return JSON.parseToJsonElement(c.inputStream.reader().readText()).jsonObject }

    private fun post(path: String, size: Long, body: InputStream, wait: Int = 30_000, step: (Long) -> Unit = {}) {
        val c = open(path, wait); c.requestMethod = "POST"; c.doOutput = true; c.setFixedLengthStreamingMode(size)
        c.outputStream.use { o -> val b = ByteArray(1 shl 16); var done = 0L; while (done < size) { val n = body.read(b, 0, minOf(b.size.toLong(), size - done).toInt()); if (n < 0) throw IOException("short"); o.write(b, 0, n); done += n; step(done) } }
        if (c.responseCode != 200) throw IOException(c.errorStream?.reader()?.readText()?.takeIf { it.length < 200 } ?: "${c.responseCode}")
        c.inputStream.use { it.readBytes() }
    }
    private fun post(path: String, body: ByteArray) = post(path, body.size.toLong(), body.inputStream())
    private fun tell(kind: String, more: Map<String, Any> = emptyMap()) = post("say", buildJsonObject { put("kind", kind); for ((k, v) in more) if (v is Number) put(k, v) else put(k, "$v") }.toString().toByteArray())
    private fun lightly(what: () -> Unit) = Thread { try { what() } catch (_: Exception) {} }.start()        // no network, or an answer that makes no sense

    private fun clock() {
        for (i in 0 until 8) {           // the quickest answer has the truest time in it
            val a = System.nanoTime() / 1e9
            try { val t = get("time")["now"]!!.jsonPrimitive.double; val b = System.nanoTime() / 1e9; if (b - a < best) { best = b - a; shift = t - (a + b) / 2 } } catch (e: Exception) { if (e is InterruptedException) throw e }
            Thread.sleep(40)
        }
        best *= 1.5
    }

    private fun words() {
        val l = get("lyrics")["lines"]!!.jsonArray.map { x -> val w = x.jsonObject["words"]!!.jsonArray.map { it.jsonArray }.map { Word(it[0].jsonPrimitive.content, it[1].jsonPrimitive.double, it[2].jsonPrimitive.double) }
            Cue(w.toMutableList(), w.firstOrNull()?.start ?: 0.0, x.jsonObject["end"]!!.jsonPrimitive.double) }
        say(Event.Lyrics(l.filter { it.words.isNotEmpty() }))
    }

    @Volatile var filming = false

    /** Begins listening for what the computer wants. */
    fun start() {
        val listen = Thread {
            var n = 0; var met = false; var lost = false
            try { while (going) try {
                if (!met) { clock(); words(); tell("ready"); met = true; say(Event.State("Ready")) }
                val m = get("next?after=$n")
                if (lost) { lost = false; say(Event.State("Ready")) }
                val at = m["n"]!!.jsonPrimitive.int; val what = m["do"]!!.jsonPrimitive.content
                if (what == "bye") { say(Event.Bye); break }
                if (at == n) continue
                n = at
                fun num(k: String) = m[k]!!.jsonPrimitive.double
                when (what) {
                    "film" -> say(Event.Film(m["take"]!!.jsonPrimitive.content, num("at")))
                    "roll" -> say(Event.Roll(num("pos"), num("at")))
                    "stop" -> say(Event.Stop(m["keep"]?.jsonPrimitive?.content == "true"))
                    "words" -> words()
                }
            } catch (e: Exception) {      // no network, or an answer that makes no sense
                if (e is InterruptedException || !going) break
                if (!lost) say(Event.Lost); lost = true; Thread.sleep(700)
            } } catch (_: InterruptedException) {}
        }
        val drift = Thread { try { while (going) { Thread.sleep(20_000); if (!filming) clock() } } catch (_: InterruptedException) {} }
        threads = listOf(listen, drift); threads.forEach { it.isDaemon = true; it.start() }
    }

    @Volatile private var busy = false
    /** A small picture for the computer's window. Skipped while the last one is still on its way. */
    fun peek(jpeg: ByteArray) { if (busy || !going) return; busy = true; lightly { try { post("peek", jpeg) } finally { busy = false } } }
    fun filmingNow() = lightly { tell("filming") }
    fun problem(text: String) = lightly { tell("problem", mapOf("value" to text)) }

    /** Sends a finished take in pieces. A piece that got lost is sent again. Blocks until it has arrived. */
    fun send(take: String, file: File, began: Double): Boolean {
        val size = file.length(); val pieces = ((size + PIECE - 1) / PIECE).toInt(); var tries = 0; var n = 0
        lightly { tell("sending") }
        while (going && n < pieces) {
            val from = n.toLong() * PIECE; val long = minOf(PIECE.toLong(), size - from)
            try { file.inputStream().use { i -> i.channel.position(from); post("chunk?take=${enc(take)}&n=$n", long, i) { say(Event.Sending((from + it).toDouble() / size)) } }; n++; tries = 0 }
            catch (_: IOException) { if (++tries > 120) return false; Thread.sleep(500) }
        }
        while (going) try { tell("end", mapOf("take" to take, "pieces" to pieces, "began" to began, "type" to "video/mp4")); return true } catch (_: IOException) { if (++tries > 120) return false; Thread.sleep(500) }
        return false
    }

    /** Sends any video that is on the phone. */
    fun clip(name: String, size: Long, body: InputStream, step: (Double) -> Unit) = post("clip?name=${enc(name)}", size, body, 120_000) { step(it.toDouble() / size) }

    fun close() { going = false; threads.forEach { it.interrupt() } }

    companion object {
        private const val PIECE = 4 shl 20
        private fun enc(s: String) = URLEncoder.encode(s, "UTF-8").replace("+", "%20")
        fun fingerprint(cert: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(MessageDigest.getInstance("SHA-256").digest(cert).copyOf(16))
        /** Address and fingerprint from the computer's code. */
        fun parse(code: String): Pair<String, String>? = Regex("(https://[\\d.]{7,15}:\\d{2,5}/[\\w-]{8,}/)#([\\w-]{22})").matchEntire(code.trim())?.let { it.groupValues[1] to it.groupValues[2] }
    }
}
