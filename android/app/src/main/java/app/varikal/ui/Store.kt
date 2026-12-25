package app.varikal.ui

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import app.varikal.core.Project
import app.varikal.media.MediaProblem
import java.io.File
import java.io.IOException

/** The projects on this phone. Each has a folder of its own with everything it uses, so nothing can go missing. */
class Store(private val context: Context) {
    class Entry(val folder: File, val name: String, val changed: Long, val picture: File?)

    val root = File(context.filesDir, "projects")

    fun list(): List<Entry> = (root.listFiles { f -> File(f, FILE).exists() } ?: emptyArray()).map { f ->
        Entry(f, nameOf(f), File(f, FILE).lastModified(), File(f, "picture.jpg").takeIf { it.exists() }) }.sortedByDescending { it.changed }

    fun nameOf(f: File): String = try { File(f, "name").readText().trim() } catch (_: IOException) { "" }.ifEmpty { "Song" }
    fun rename(f: File, name: String) = File(f, "name").writeText(name.trim().ifEmpty { "Song" }.take(80))
    fun make(name: String): File = File(root, app.varikal.core.newId()).apply { mkdirs(); rename(this, name) }
    fun delete(f: File) { if (f.parentFile == root) f.deleteRecursively() }
    fun size(f: File) = f.walkTopDown().filter { it.isFile }.sumOf { it.length() }

    fun copy(f: File): File {
        if (root.usableSpace < size(f) + SPARE) throw MediaProblem("There is not enough free space for a copy.")
        val to = make(nameOf(f) + " copy")
        for (x in f.listFiles().orEmpty()) if (x.isFile && x.name != "name") x.copyTo(File(to, x.name), true)
        return to
    }

    fun load(f: File): Project = home(Project.fromJson(File(f, FILE).readText()), f)

    /** The whole new file is there before the old one goes, so a flat battery cannot take the project with it. */
    fun save(f: File, json: String) {
        if (!f.exists()) return
        val part = File(f, "$FILE.part"); part.outputStream().use { it.write(json.toByteArray()); it.fd.sync() }
        if (!part.renameTo(File(f, FILE))) throw IOException("rename")
    }

    /** The folder may be somewhere else than last time, as after a move to a new phone or a copy. */
    private fun home(p: Project, f: File): Project {
        fun here(path: String): String { if (path.isEmpty()) return path; val x = File(f, File(path).name); return if (x.exists()) x.path else path }
        p.video = here(p.video); p.pieces.forEach { it.path = here(it.path) }
        return p
    }

    fun nameOf(uri: Uri): String = (if (uri.scheme == "file") uri.lastPathSegment else context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null })
        ?.substringAfterLast('/') ?: "Video.mp4"

    /** Copies a chosen file into a project. The user's own file is never touched. */
    fun bring(uri: Uri, folder: File, step: (Double) -> Unit): File {
        val r = context.contentResolver; val name = nameOf(uri)
        val size = r.openAssetFileDescriptor(uri, "r")?.use { it.length } ?: -1
        if (size > 0 && folder.usableSpace < size + SPARE) throw MediaProblem("There is not enough free space. ${(size + SPARE) / 1_000_000} MB is needed.")
        val kind = r.getType(uri).orEmpty()
        var end = name.substringAfterLast('.', "").lowercase().filter { it.isLetterOrDigit() }.take(5)
        if (kind.startsWith("image/") && end !in setOf("jpg", "jpeg", "png", "webp", "heic")) end = "jpg"
        if (end.isEmpty()) end = if (kind.startsWith("audio/")) "m4a" else "mp4"
        val to = free(folder, name.substringBeforeLast('.'), end)
        try {
            (r.openInputStream(uri) ?: throw MediaProblem("That file could not be opened.")).use { i -> to.outputStream().use { o ->
                val b = ByteArray(1 shl 17); var done = 0L
                while (true) { if (Thread.interrupted()) throw InterruptedException(); val n = i.read(b); if (n < 0) break; o.write(b, 0, n); done += n; if (size > 0) step(done.toDouble() / size) }
            } }
        } catch (e: Exception) { to.delete(); throw if (e is IOException || e is SecurityException) MediaProblem("The file could not be copied. If it is in the cloud, download it first.", e) else e }
        return to
    }

    fun free(folder: File, name: String, end: String): File {
        val stem = name.replace(Regex("[^\\p{L}\\p{M}\\p{N} _-]"), "").trim().take(50).ifEmpty { "File" }
        var f = File(folder, "$stem.$end"); var n = 2
        while (f.exists()) f = File(folder, "$stem ${n++}.$end")
        return f
    }

    companion object { const val FILE = "project.varikal"; private const val SPARE = 200_000_000L }
}
