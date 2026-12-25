package app.varikal.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.animation.core.animateFloat
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Fill
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale
import kotlin.math.roundToInt

private val drawn = HashMap<String, List<Pair<Path, Mark>>>()

@Composable
fun Icon(name: String, size: Dp = 22.dp, tint: Color = LocalContentColor.current) {
    val marks = remember(name) { drawn.getOrPut(name) { ICONS.getValue(name).map { PathParser().parsePathString(it.d).toPath() to it } } }
    Canvas(Modifier.size(size)) { scale(this.size.width / 24f, Offset.Zero) { for ((p, m) in marks)
        drawPath(p, tint, style = if (m.fill) Fill else Stroke(m.width, cap = StrokeCap.Round, join = StrokeJoin.Round, pathEffect = if (m.dash) PathEffect.dashPathEffect(floatArrayOf(2f, 2.6f)) else null)) } }
}

// --- words
@Composable fun Head(text: String, modifier: Modifier = Modifier) = Text(text, modifier.padding(top = 10.dp, bottom = 2.dp).semantics { heading() }, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = look.text)
@Composable fun Title(text: String, modifier: Modifier = Modifier, size: TextUnit = 24.sp) = Text(text, modifier.semantics { heading() }, fontWeight = FontWeight.Bold, fontSize = size, lineHeight = size * 1.2, color = look.text)
@Composable fun Note(text: String, modifier: Modifier = Modifier, color: Color = look.muted) = Text(text, modifier, fontSize = 13.5.sp, lineHeight = 19.sp, color = color)

/** What a control is for, told by holding a finger on it. */
val LocalTell = staticCompositionLocalOf<(String) -> Unit> { {} }

// --- buttons
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun Press(text: String, modifier: Modifier = Modifier, icon: String? = null, main: Boolean = false, enabled: Boolean = true, tip: String = "", hue: Hue = Hue.VIOLET, act: () -> Unit) {
    val touch = remember { MutableInteractionSource() }; val tell = LocalTell.current
    val ink = if (main) Color.White else look.text
    Row((if (main && enabled) modifier.lit(hue, 16.dp) else modifier.raised(16.dp, 4.dp)).combinedClickable(touch, ripple(), enabled, role = Role.Button, onLongClick = if (tip.isEmpty()) null else ({ tell(tip) }), onClick = act)
        .heightIn(min = 48.dp).padding(horizontal = 16.dp, vertical = 10.dp).alpha(if (enabled) 1f else .45f), Arrangement.Center, Alignment.CenterVertically) {
        val c = if (main && enabled) ink else look.text
        if (icon != null) { Icon(icon, 20.dp, c); if (text.isNotEmpty()) Spacer(Modifier.width(8.dp)) }
        if (text.isNotEmpty()) Text(text, color = c, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, textAlign = TextAlign.Center)
    }
}
@Composable internal fun ripple() = androidx.compose.material3.ripple()

/** A round button with only an icon. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun Round(icon: String, name: String, modifier: Modifier = Modifier, on: Boolean = false, enabled: Boolean = true, size: Dp = 48.dp, main: Boolean = false, hue: Hue = Hue.VIOLET, flat: Boolean = false, act: () -> Unit) {
    val tell = LocalTell.current
    Box(modifier.size(size).semantics { contentDescription = name }.combinedClickable(remember { MutableInteractionSource() }, if (flat) ripple() else null, enabled, role = Role.Button, onLongClick = { tell(name) }, onClick = act), Alignment.Center) {
        val inner = size - 6.dp
        Box((if (main) Modifier.lit(hue, inner / 2) else if (on) Modifier.inset(inner / 2) else if (flat) Modifier else Modifier.raised(inner / 2, 4.dp)).size(inner), Alignment.Center) {
            Icon(icon, size * .46f, (if (main) Color.White else if (on) look.accent else look.text).copy(alpha = if (enabled) 1f else .35f)) }
    }
}

/** A small tool with its name below. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun Tool(icon: String, name: String, tip: String = "", on: Boolean = false, enabled: Boolean = true, act: () -> Unit) {
    val tell = LocalTell.current; val c = (if (on) look.accent else look.text).copy(alpha = if (enabled) 1f else .35f)
    Column((if (on) Modifier.inset(14.dp) else Modifier.clip(RoundedCornerShape(14.dp))).combinedClickable(remember { MutableInteractionSource() }, ripple(), enabled, role = Role.Button, onLongClick = { tell(tip.ifEmpty { name }) }, onClick = act)
        .semantics { if (on) stateDescription = "On" }.widthIn(min = 62.dp).heightIn(min = 54.dp).padding(horizontal = 6.dp, vertical = 6.dp), Arrangement.Center, Alignment.CenterHorizontally) {
        Icon(icon, 21.dp, c); Spacer(Modifier.height(4.dp)); Text(name, color = c, fontSize = 11.5.sp, lineHeight = 13.sp, maxLines = 1) }
}

// --- choices
@Composable
fun <T> Segments(items: Map<T, String>, value: T, modifier: Modifier = Modifier, enabled: Boolean = true, icons: Map<T, String> = emptyMap(), set: (T) -> Unit) {
    Row(modifier.fillMaxWidth().inset(16.dp).alpha(if (enabled) 1f else .45f).padding(4.dp).height(IntrinsicSize.Min), Arrangement.spacedBy(3.dp)) {
        for ((k, text) in items) { val on = k == value
            Box((if (on) Modifier.raised(12.dp, 2.5.dp, look.float, look.top) else Modifier.clip(RoundedCornerShape(12.dp))).weight(1f).fillMaxHeight().heightIn(min = 42.dp).selectable(on, enabled = enabled, role = Role.RadioButton) { set(k) }
                .semantics { contentDescription = text }.padding(horizontal = 4.dp, vertical = 5.dp), Alignment.Center) {
                val c = if (on) look.accent else look.text
                icons[k]?.let { Icon(it, 20.dp, c) } ?: Text(text, color = c, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, lineHeight = 16.sp, textAlign = TextAlign.Center) } }
    }
}

@Composable
fun Tick(text: String, on: Boolean, modifier: Modifier = Modifier, tip: String = "", enabled: Boolean = true, set: (Boolean) -> Unit) {
    val at by animateFloatAsState(if (on) 1f else 0f, label = "switch")
    Column(modifier.fillMaxWidth().alpha(if (enabled) 1f else .45f).toggleable(on, enabled = enabled, role = Role.Switch, onValueChange = set).heightIn(min = 48.dp).padding(vertical = 6.dp), Arrangement.Center) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(text, Modifier.weight(1f).padding(end = 12.dp), fontSize = 15.sp)
            Box((if (on) Modifier.lit(Hue.VIOLET, 14.dp, 2.dp) else Modifier.inset(14.dp, fill = look.track)).size(48.dp, 28.dp).padding(4.dp)) {
                Box(Modifier.offset(x = 20.dp * at).size(20.dp).clip(CircleShape).background(Brush.verticalGradient(listOf(look.knob, look.knobLow)))) }
        }
        if (tip.isNotEmpty()) Note(tip, Modifier.padding(end = 60.dp))
    }
}

/** Opens a list to choose from. */
@Composable
fun <T> Pick(name: String, items: Map<T, String>, value: T?, modifier: Modifier = Modifier, enabled: Boolean = true, none: String = "Choose…", show: @Composable (T, String) -> Unit = { _, s -> Text(s) }, set: (T) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(modifier.fillMaxWidth().alpha(if (enabled) 1f else .45f), verticalAlignment = Alignment.CenterVertically) {
        if (name.isNotEmpty()) Text(name, Modifier.width(104.dp).padding(end = 8.dp), fontSize = 14.sp)
        Box(Modifier.weight(1f)) {
            Row(Modifier.raised(14.dp, 3.dp).fillMaxWidth().clickable(enabled, role = Role.DropdownList) { open = true }.semantics { contentDescription = "$name ${items[value] ?: none}" }.heightIn(min = 46.dp).padding(start = 14.dp, end = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.weight(1f)) { if (value != null && value in items) show(value, items.getValue(value)) else Text(none, color = look.muted) }; Icon("down", 18.dp, look.muted) }
            DropdownMenu(open, { open = false }, Modifier.heightIn(max = 420.dp), shape = RoundedCornerShape(16.dp), containerColor = look.float) {
                for ((k, v) in items) DropdownMenuItem({ show(k, v) }, { open = false; set(k) }, trailingIcon = if (k == value) ({ Icon("check", 18.dp, look.accent) }) else null) }
        }
    }
}

// --- sliders
fun shown(v: Double, step: Double) = if (step >= 1 || kotlin.math.abs(v - Math.rint(v)) < 1e-9 && step >= .5) "${v.roundToInt()}" else String.format(Locale.ROOT, if (step < .1) "%.2f" else "%.1f", v)

/** A value to slide. Tapping its name tells what it does, tapping twice on the bar puts it back. [scale] turns the stored value into the shown one. */
@Composable
fun Slide(name: String, value: Double, lo: Double, hi: Double, step: Double = 1.0, unit: String = "", default: Double = 0.0, scale: Double = 1.0, tip: String = "", hue: Hue = Hue.VIOLET, enabled: Boolean = true, set: (Double) -> Unit) {
    var told by remember { mutableStateOf(false) }; val feel = LocalHapticFeedback.current; val focus = LocalFocusManager.current
    val now = value * scale; val send by rememberUpdatedState { v: Double -> val x = (Math.rint(v / step) * step).coerceIn(lo, hi); if (kotlin.math.abs(x - now) > 1e-9) { if (x == default * scale) feel.performHapticFeedback(HapticFeedbackType.TextHandleMove); set(x / scale) } }
    Column(Modifier.fillMaxWidth().alpha(if (enabled) 1f else .45f).semantics(mergeDescendants = true) { contentDescription = name; stateDescription = shown(now, step) + unit
        progressBarRangeInfo = ProgressBarRangeInfo(now.toFloat(), lo.toFloat()..hi.toFloat()); if (enabled) setProgress { send(it.toDouble()); true } }) {
        Row(Modifier.fillMaxWidth().heightIn(min = 26.dp).clickable(enabled = tip.isNotEmpty(), onClickLabel = "what this does") { told = !told }, verticalAlignment = Alignment.Bottom) {
            Text(name, Modifier.weight(1f), fontSize = 14.sp); Text(shown(now, step) + unit, fontSize = 13.5.sp, color = if (kotlin.math.abs(now - default * scale) < 1e-9) look.muted else look.accent, fontWeight = FontWeight.SemiBold) }
        if (told) Note(tip, Modifier.padding(top = 2.dp))
        val l = look
        Box(Modifier.fillMaxWidth().height(38.dp).then(if (!enabled) Modifier else Modifier.pointerInput(lo, hi) {
            detectTapGestures(onDoubleTap = { send(default * scale) }, onTap = { focus.clearFocus(); val k = ((it.x - 14.dp.toPx()) / (size.width - 28.dp.toPx())).coerceIn(0f, 1f); send(lo + k * (hi - lo)) }) }.pointerInput(lo, hi) {
            // Sideways moves the value, up and down still scrolls the page.
            var from = 0.0; var gone = 0f
            detectHorizontalDragGestures(onDragStart = { focus.clearFocus(); from = ((it.x - 14.dp.toPx()) / (size.width - 28.dp.toPx())).coerceIn(0f, 1f) * (hi - lo) + lo; gone = 0f }) { e, dx -> e.consume(); gone += dx; send(from + gone / (size.width - 28.dp.toPx()) * (hi - lo)) } }), Alignment.Center) {
            Box(Modifier.fillMaxWidth().padding(horizontal = 6.dp).height(10.dp).inset(5.dp, 2.dp, l.track))
            Canvas(Modifier.fillMaxSize()) {
                val a = 14.dp.toPx(); val w = size.width - 2 * a; val y = size.height / 2
                fun at(v: Double) = a + w * ((v - lo) / (hi - lo)).toFloat().coerceIn(0f, 1f)
                val zero = if (lo < 0 && hi > 0) at(0.0) else a - 8.dp.toPx(); val x = at(now); val h = 6.dp.toPx()
                if (kotlin.math.abs(x - zero) > 1) drawRoundRect(Brush.horizontalGradient(listOf(hue.a, hue.b), a, a + w), Offset(minOf(zero, x), y - h / 2), Size(kotlin.math.abs(x - zero), h), CornerRadius(h / 2))
                drawCircle(l.shade.copy(alpha = .45f), 12.dp.toPx(), Offset(x + 1.dp.toPx(), y + 2.dp.toPx())); drawCircle(Brush.verticalGradient(listOf(l.knob, l.knobLow), y - 11.dp.toPx(), y + 11.dp.toPx()), 11.dp.toPx(), Offset(x, y)); drawCircle(hue.a, 3.5.dp.toPx(), Offset(x, y))
            }
        }
    }
}

// --- typing
@Composable
fun Field(value: String, name: String, modifier: Modifier = Modifier, hint: String = "", lines: Int = 1, number: Boolean = false, done: (() -> Unit)? = null, set: (String) -> Unit) {
    val focus = LocalFocusManager.current
    BasicTextField(value, set, modifier.fillMaxWidth().inset(14.dp).semantics { contentDescription = name }.heightIn(min = 48.dp).padding(horizontal = 14.dp, vertical = 13.dp), singleLine = lines == 1, minLines = lines, maxLines = if (lines == 1) 1 else 14,
        textStyle = TextStyle(fontFamily = Type.family, fontWeight = FontWeight.Medium, color = look.text, fontSize = 16.sp, lineHeight = 23.sp), cursorBrush = SolidColor(look.accent),
        keyboardOptions = KeyboardOptions(keyboardType = if (number) KeyboardType.Decimal else KeyboardType.Text, imeAction = if (lines == 1) ImeAction.Done else ImeAction.Default, autoCorrectEnabled = false), keyboardActions = KeyboardActions(onDone = { focus.clearFocus(); done?.invoke() }),
        decorationBox = { inner -> Box { if (value.isEmpty()) Text(hint, color = look.muted, fontSize = 16.sp); inner() } })
}

/** A number of seconds, taken over when typing ends. */
@Composable
fun Seconds(name: String, value: Double, modifier: Modifier = Modifier, set: (Double) -> Unit) {
    var text by remember(value) { mutableStateOf(String.format(Locale.ROOT, "%.3f", value).trimEnd('0').let { if (it.endsWith(".")) it + "0" else it }) }; var on by remember { mutableStateOf(false) }
    fun send() { text.replace(',', '.').toDoubleOrNull()?.let { if (kotlin.math.abs(it - value) > 5e-4) set(it) } }
    Column(modifier) { Note(name, Modifier.padding(bottom = 3.dp)); Field(text, name, Modifier.onFocusChanged { f -> val it = f.isFocused; if (on && !it) send(); on = it }, number = true) { text = it.filter { c -> c.isDigit() || c in ".,-" } } }
}

// --- colour
val SWATCHES = listOf("#FFFFFF", "#F6EBD3", "#FFD23F", "#F0A13A", "#FF7A59", "#E5484D", "#FF9BB3", "#C77DFF", "#7C5CFF", "#4DA3FF", "#4CC9F0", "#7DF0C4", "#52C41A", "#8D99AE", "#2B2D42", "#101014")

@Composable
fun Hued(name: String, value: String, see: Boolean = false, set: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable(onClickLabel = "change $name") { open = !open }.heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(name, Modifier.weight(1f), fontSize = 14.sp); Text(value.takeLast(6).uppercase(), Modifier.padding(end = 10.dp), fontSize = 13.sp, color = look.muted)
        Box(Modifier.raised(12.dp, 3.dp).size(56.dp, 34.dp).padding(4.dp).clip(RoundedCornerShape(9.dp)).background(paint(value))) }
    if (open) Column(Modifier.padding(bottom = 8.dp)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(2.dp)) { for (s in SWATCHES) Box(Modifier.size(44.dp).clickable(role = Role.Button) { set("#" + (if (see) value.trimStart('#').let { if (it.length == 8) it.take(2) else "FF" } else "") + s.drop(1)) }.semantics { contentDescription = "Colour $s" }.padding(5.dp).clip(CircleShape).background(paint(s)).border(1.dp, look.line, CircleShape)) }
        val hsv = FloatArray(3).also { android.graphics.Color.colorToHSV(paint(value).toArgb(), it) }; val a = (paint(value).alpha * 255).roundToInt()
        var h by remember { mutableFloatStateOf(hsv[0]) }; if (hsv[1] > .02f && hsv[2] > .02f && kotlin.math.abs(h - hsv[0]) > 2) h = hsv[0]
        fun send(h: Float, s: Float, v: Float, a: Int) = set(if (see) String.format("#%08X", android.graphics.Color.HSVToColor(a, floatArrayOf(h, s, v))) else String.format("#%06X", android.graphics.Color.HSVToColor(floatArrayOf(h, s, v)) and 0xFFFFFF))
        Slide("Hue", h.toDouble(), 0.0, 360.0, 1.0, "°", h.toDouble()) { h = it.toFloat(); send(h, maxOf(hsv[1], .05f), maxOf(hsv[2], .05f), a) }
        Slide("Strength", hsv[1].toDouble(), 0.0, 100.0, 1.0, " %", hsv[1].toDouble(), 100.0) { send(h, it.toFloat(), hsv[2], a) }
        Slide("Brightness", hsv[2].toDouble(), 0.0, 100.0, 1.0, " %", hsv[2].toDouble(), 100.0) { send(h, hsv[1], it.toFloat(), a) }
        if (see) Slide("Solid", a / 255.0, 0.0, 100.0, 1.0, " %", 1.0, 100.0) { send(h, hsv[1], hsv[2], (it * 255).roundToInt()) }
    }
}
fun paint(s: String) = Color(app.varikal.render.CaptionPainter.colour(s))

// --- places to put things
@Composable
fun Card(modifier: Modifier = Modifier, pad: Dp = 16.dp, content: @Composable ColumnScope.() -> Unit) = Column(modifier.raised(22.dp, 6.dp, look.cardTop, look.cardBottom).padding(pad), Arrangement.spacedBy(8.dp), content = content)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Sheet(title: String, close: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    ModalBottomSheet(close, sheetState = rememberModalBottomSheetState(true), containerColor = look.card, contentColor = look.text, shape = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp), sheetMaxWidth = 560.dp) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 24.dp).imePadding(), Arrangement.spacedBy(10.dp)) { Title(title, size = 20.sp); content() } }
}

@Composable
fun Bar(share: Double, modifier: Modifier = Modifier) {
    val l = look; val t = rememberInfinite()
    Box(modifier.fillMaxWidth().height(12.dp).inset(6.dp, 2.dp, l.track).semantics { progressBarRangeInfo = if (share < 0) ProgressBarRangeInfo.Indeterminate else ProgressBarRangeInfo(share.toFloat(), 0f..1f) }) {
        Canvas(Modifier.fillMaxSize().padding(2.dp)) { val r = CornerRadius(size.height / 2)
            if (share >= 0) drawRoundRect(Hue.VIOLET.brush, size = Size(maxOf(size.height, size.width * share.toFloat().coerceIn(0f, 1f)), size.height), cornerRadius = r)
            else drawRoundRect(Hue.VIOLET.brush, Offset((size.width * .7f) * t.value, 0f), Size(size.width * .3f, size.height), r) } }
}
@Composable private fun rememberInfinite(): State<Float> = androidx.compose.animation.core.rememberInfiniteTransition(label = "bar").animateFloat(0f, 1f, androidx.compose.animation.core.infiniteRepeatable(androidx.compose.animation.core.tween(1100), androidx.compose.animation.core.RepeatMode.Reverse), label = "bar")

fun clock(t: Double): String { val s = maxOf(0.0, t); return String.format(Locale.ROOT, "%d:%04.1f", (s / 60).toInt(), kotlin.math.floor(s % 60 * 10) / 10) }
@Suppress("unused") @Composable fun Ellipsis(text: String, modifier: Modifier = Modifier) = Text(text, modifier, maxLines = 1, overflow = TextOverflow.Ellipsis)
