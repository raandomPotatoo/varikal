package app.varikal.speech

import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/** The large files that do the listening. Each is fetched once, checked, and used only on the phone. */
enum class Model(val file: String, val about: String, val bytes: Long, val sha256: String, val url: String) {
    LISTEN("listen.onnx", "Listens for words in Malayalam, Tamil and Hindi", 328_094_283, "38a6cc569d46eb382f27d85b3208b883e834ff281b2057a606ec79e4ae501545",
        "https://huggingface.co/OpenVoiceOS-Model-Exports/omnilingual-asr-ctc-300m-onnx/resolve/98c94f141593f68cbd5f180d267ca9b8e92f2a3f/model.int8.onnx"),
    SEPARATE("separate.onnx", "Tells the singer from the music", 165612636, "d05c269d0178d2a72ad484b10b11dd370193fc923201c3b27a99f848745db70a",
        "https://huggingface.co/StemSplitio/htdemucs-onnx/resolve/d54ed9eb60e258ea82131c6ee14578628816456a/htdemucs_fp16weights.onnx");
}

class ModelProblem(message: String, cause: Throwable? = null) : Exception(message, cause)

class Models(private val folder: File) {
    fun file(m: Model) = File(folder, m.file)
    fun here(m: Model) = file(m).exists()
    fun remove(m: Model) { file(m).delete(); File(folder, m.file + ".part").delete() }

    /** Fetches a model, going on where an earlier try stopped. [stop] is asked now and then. */
    fun fetch(m: Model, url: String = m.url, sha: String = m.sha256, stop: () -> Boolean = { false }, step: (Double) -> Unit): File {
        val out = file(m); if (out.exists()) return out
        folder.mkdirs()
        val part = File(folder, m.file + ".part")
        if (folder.usableSpace < m.bytes - part.length() + 200_000_000) throw ModelProblem("There is not enough free space. ${m.bytes / 1_000_000 + 200} MB is needed.")
        try {
            val c = URL(url).openConnection() as HttpURLConnection
            c.connectTimeout = 20_000; c.readTimeout = 30_000; c.setRequestProperty("User-Agent", "Varikal")
            val had = part.length(); if (had > 0) c.setRequestProperty("Range", "bytes=$had-")
            val code = c.responseCode
            if (code == 416) { part.delete(); throw ModelProblem("The download has to start again. Try once more.") }
            if (code !in 200..299) throw ModelProblem("The download is not available right now (error $code). Try again later.")
            val goes = code == 206; var done = if (goes) had else 0L; val all = done + c.contentLengthLong
            c.inputStream.use { i -> java.io.FileOutputStream(part, goes).use { o ->
                val b = ByteArray(1 shl 16)
                while (true) { if (stop()) throw InterruptedException(); val n = i.read(b); if (n < 0) break; o.write(b, 0, n); done += n; if (all > 0) step(done.toDouble() / all) }
            } }
        } catch (e: IOException) { throw ModelProblem("The download stopped. Check the internet connection and try again; it goes on where it stopped.", e) }
        // Only the exact file this version of the app was tested with is ever opened.
        val d = MessageDigest.getInstance("SHA-256"); part.inputStream().use { i -> val b = ByteArray(1 shl 16); while (true) { val n = i.read(b); if (n < 0) break; d.update(b, 0, n) } }
        if (d.digest().joinToString("") { "%02x".format(it) } != sha) { part.delete(); throw ModelProblem("The download arrived damaged and was removed. Try again.") }
        if (!part.renameTo(out)) throw ModelProblem("The download could not be saved.")
        return out
    }
}
