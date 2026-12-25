package app.varikal.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.dropShadow
import androidx.compose.ui.draw.innerShadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.shadow.Shadow
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The colours of the PC program, day and night. */
class Look(
    val night: Boolean, val card: Color, val well: Color, val line: Color, val text: Color, val muted: Color, val faint: Color,
    val accent: Color, val accentSoft: Color, val playhead: Color, val check: Color, val good: Color,
    val top: Color, val bottom: Color, val windowA: Color, val windowB: Color, val track: Color, val float: Color,
    val knob: Color, val knobLow: Color, val cardTop: Color, val cardBottom: Color, val rim: Color, val shade: Color, val shine: Color,
    val shadeBy: Float, val shineBy: Float, val captionInk: Color,
)

private fun c(v: Long) = Color(if (v > 0xFFFFFF) v else 0xFF000000 or v)

val DAY = Look(false, c(0xEDF4FC), c(0xDBE6F3), c(0xC3D3E6), c(0x2B3A55), c(0x4C5F7D), c(0x8C9DB8), c(0x6A4FCB), c(0xDCD9F8), c(0xE8407F), c(0xE07B2E), c(0x1F8A5B),
    c(0xF4F9FE), c(0xE1ECF7), c(0xECF4FD), c(0xD5E3F2), c(0xCBD9EA), c(0xFAFCFF), c(0xFFFFFF), c(0xEAF2FB), c(0xF0F6FD), c(0xE2ECF7), c(0xBEFFFFFF), c(0x8FADCF), c(0xFFFFFF), 1f, 1f, c(0x15304A))
val NIGHT = Look(true, c(0x2A3241), c(0x1E242F), c(0x414C60), c(0xE8EDF7), c(0xAAB7CE), c(0x6B7890), c(0xB3A3FF), c(0x454070), c(0xFF6B9F), c(0xF5A05C), c(0x62D6A2),
    c(0x343E50), c(0x29313F), c(0x272F3D), c(0x1F2530), c(0x181D27), c(0x364052), c(0xCBD5E6), c(0x9AA8C0), c(0x2D3646), c(0x262E3B), c(0x1EFFFFFF), c(0x0B0E14), c(0x5A6985), 1.35f, .28f, c(0x0F2438))

enum class Hue(val a: Color, val b: Color) { VIOLET(c(0x5768E2), c(0x8E4BCB)), BLUE(c(0x64B0F6), c(0x62D3D6)), ORANGE(c(0xF6C35A), c(0xF08F5C)), PINK(c(0xF5739C), c(0xE26ADB));
    val brush get() = Brush.horizontalGradient(listOf(a, b)); val slant get() = Brush.linearGradient(listOf(a, b)) }

val LocalLook = staticCompositionLocalOf { DAY }
val look @Composable get() = LocalLook.current

object Type { lateinit var family: FontFamily }

@Composable
fun Theme(choice: String, content: @Composable () -> Unit) {
    val night = when (choice) { "dark" -> true; "light" -> false; else -> isSystemInDarkTheme() }
    val l = if (night) NIGHT else DAY
    val assets = LocalContext.current.assets
    val family = androidx.compose.runtime.remember { FontFamily(Font("fonts/VarikalUI-Medium.ttf", assets, FontWeight.Medium), Font("fonts/VarikalUI-SemiBold.ttf", assets, FontWeight.SemiBold), Font("fonts/VarikalUI-Bold.ttf", assets, FontWeight.Bold)) }
    Type.family = family
    val scheme = (if (night) darkColorScheme() else lightColorScheme()).copy(primary = l.accent, onPrimary = Color.White, background = l.windowA, onBackground = l.text, surface = l.card, onSurface = l.text,
        surfaceContainer = l.float, surfaceContainerLow = l.float, surfaceContainerHigh = l.float, surfaceContainerHighest = l.well, onSurfaceVariant = l.muted, outline = l.line, secondaryContainer = l.accentSoft, onSecondaryContainer = l.text)
    val base = MaterialTheme.typography
    MaterialTheme(scheme, typography = base.copy(bodyLarge = base.bodyLarge.copy(fontFamily = family), bodyMedium = base.bodyMedium.copy(fontFamily = family), labelLarge = base.labelLarge.copy(fontFamily = family))) {
        CompositionLocalProvider(LocalLook provides l, androidx.compose.material3.LocalTextStyle provides TextStyle(fontFamily = family, fontWeight = FontWeight.Medium, color = l.text, fontSize = 15.sp, lineHeight = 20.sp), content = content)
    }
}

/** The page behind everything. */
@Composable fun Modifier.page(): Modifier = background(Brush.verticalGradient(listOf(look.windowA, look.windowB)))

private fun shade(l: Look, d: Dp, by: Float) = Shadow(radius = d * 1.5f, color = l.shade, offset = DpOffset(d * .7f, d * .7f), alpha = (by * l.shadeBy).coerceAtMost(1f))
private fun shine(l: Look, d: Dp, by: Float) = Shadow(radius = d * 1.5f, color = l.shine, offset = DpOffset(-d * .7f, -d * .7f), alpha = by * l.shineBy)

/** Stands out of the page: lit from the upper left, with its shadow to the lower right. */
@Composable
fun Modifier.raised(radius: Dp = 16.dp, depth: Dp = 5.dp, top: Color = look.top, bottom: Color = look.bottom): Modifier {
    val l = look; val s = RoundedCornerShape(radius)
    return dropShadow(s, shine(l, depth, .95f)).dropShadow(s, shade(l, depth, .55f)).clip(s).background(Brush.verticalGradient(listOf(top, bottom))).border(1.dp, l.rim, s)
}

/** Pressed into the page. */
@Composable
fun Modifier.inset(radius: Dp = 12.dp, depth: Dp = 3.dp, fill: Color = look.well): Modifier {
    val l = look; val s = RoundedCornerShape(radius)
    return clip(s).background(fill).innerShadow(s, shade(l, depth, .75f)).innerShadow(s, shine(l, depth, .85f))
}

/** A coloured bar that glows a little. */
@Composable
fun Modifier.lit(hue: Hue, radius: Dp = 16.dp, depth: Dp = 4.dp, glow: Boolean = true): Modifier {
    val s: Shape = RoundedCornerShape(radius)
    return (if (glow) dropShadow(s, Shadow(radius = depth * 2, color = hue.b, offset = DpOffset(0.dp, depth * .7f), alpha = .5f)) else this).clip(s).background(hue.slant)
}
