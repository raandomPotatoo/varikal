package app.varikal.render

import android.content.res.AssetManager
import android.graphics.Typeface
import java.io.File

/** The caption fonts that come with the app, and any the user added. */
class Fonts(private val assets: AssetManager, private val own: File) {
    private class Font(val file: String, val lo: Int = 0, val hi: Int = 0)

    private val made = HashMap<Triple<String, Int, Boolean>, Typeface>()
    private val poppins = mapOf(500 to "Poppins-Medium.ttf", 600 to "Poppins-SemiBold.ttf", 800 to "Poppins-ExtraBold.ttf")

    val names: List<String> get() = listOf("Poppins") + (BUILT_IN.keys + added().map { it.nameWithoutExtension }).sorted()

    private fun added() = own.listFiles { f -> f.extension.lowercase() in setOf("ttf", "otf") }?.toList() ?: emptyList()

    /** The weights a font can show. */
    fun weights(name: String): IntRange? = if (name == "Poppins") 500..800 else BUILT_IN[name]?.takeIf { it.hi > 0 }?.let { it.lo..it.hi }

    @Synchronized
    fun face(name: String, weight: Int, italic: Boolean): Typeface = made.getOrPut(Triple(name, weight, italic)) {
        val base = try {
            if (name == "Poppins") Typeface.createFromAsset(assets, "fonts/" + poppins.getValue(if (weight < 550) 500 else if (weight <= 700) 600 else 800))
            else BUILT_IN[name]?.let { f ->
                val b = Typeface.Builder(assets, "fonts/${f.file}")
                if (f.hi > 0) b.setFontVariationSettings("'wght' ${weight.coerceIn(f.lo, f.hi)}")
                b.build()
            } ?: added().firstOrNull { it.nameWithoutExtension == name }?.let { Typeface.createFromFile(it) }
        } catch (_: RuntimeException) { null } ?: Typeface.create(Typeface.DEFAULT, weight.coerceIn(1, 1000), false)
        base
    }

    companion object {
        private val BUILT_IN = mapOf("Anton" to Font("Anton-Regular.ttf"), "Archivo" to Font("Archivo.ttf", 100, 900), "Baloo 2" to Font("Baloo2.ttf", 400, 800),
            "Bebas Neue" to Font("BebasNeue-Regular.ttf"), "Caveat Brush" to Font("CaveatBrush-Regular.ttf"), "DM Serif Display" to Font("DMSerifDisplay-Regular.ttf"),
            "Montserrat" to Font("Montserrat.ttf", 100, 900), "Pacifico" to Font("Pacifico-Regular.ttf"), "Playfair Display" to Font("PlayfairDisplay.ttf", 400, 900),
            "Quicksand" to Font("Quicksand.ttf", 300, 700), "Space Grotesk" to Font("SpaceGrotesk.ttf", 300, 700))
    }
}
