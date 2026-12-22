package com.minitools.scsignature

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.shape.CutCornerShape
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.cos
import kotlin.math.sin

// V3 "quiet and simple" kit (owner's concept 22.11): no boxes — a group is a title, one thin line and air;
// state is a word (ACT / ARM / OFF / ON, "—" when the game did not send it); one accent for alarms
// (caution / alert), everything else three tones of the theme; four font sizes; tabular digits.
// The Gatac slant only on annunciator lamps and gauge segments, and only for verified cockpit themes.

@Composable
fun QText(
    text: String,
    size: TextUnit,
    color: Color = LocalTheme.current.text,
    weight: FontWeight = FontWeight.Medium,
    tracking: Float = 0f,
    maxLines: Int = Int.MAX_VALUE,
    modifier: Modifier = Modifier,
    align: TextAlign? = null,
    strike: Boolean = false,
) {
    val t = LocalTheme.current
    Text(
        text = text,
        modifier = modifier,
        maxLines = maxLines,
        overflow = TextOverflow.Ellipsis,
        style = TextStyle(
            fontFamily = t.family,
            fontSize = size,
            fontWeight = weight,
            color = color,
            letterSpacing = if (tracking > 0f) (tracking + t.extraTracking).sp else 0.sp,
            fontFeatureSettings = "tnum",
            textAlign = align ?: TextAlign.Unspecified,
            textDecoration = if (strike) androidx.compose.ui.text.style.TextDecoration.LineThrough else null,
        ),
    )
}

/** Interface state word (ON / OFF / YES / NO and the IFCS ACT / ARM) in the interface language; anything else as is. */
@Composable
fun stateWord(code: String): String = when (code) {
    "ON" -> stringResource(R.string.state_on)
    "OFF" -> stringResource(R.string.state_off)
    "ACT" -> stringResource(R.string.state_act)
    "ARM" -> stringResource(R.string.state_arm)
    "YES" -> stringResource(R.string.state_yes)
    "NO" -> stringResource(R.string.state_no)
    else -> code
}

@Composable
fun onOff(b: Boolean): String = stringResource(if (b) R.string.state_on else R.string.state_off)

@Composable
fun yesNo(b: Boolean): String = stringResource(if (b) R.string.state_yes else R.string.state_no)

/** Small spaced caps label. */
@Composable
fun QLabel(text: String, color: Color = LocalTheme.current.dim, modifier: Modifier = Modifier, maxLines: Int = 1) {
    QText(text.uppercase(), LocalSizes.current.s, color, FontWeight.SemiBold, tracking = 2f, maxLines = maxLines, modifier = modifier)
}

/** Instrument surface shared by the flight and body consoles. */
@Composable
fun InstrumentSection(title: String? = null, detail: String? = null, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    val t = LocalTheme.current
    val layout = LocalInstrumentLayout.current
    val compact = layout == InstrumentLayout.Dense || t.spec.id in setOf("drake", "anvil", "misc")
    Column(
        modifier.fillMaxWidth().instrumentFrame(t).padding(horizontal = if (compact) 10.dp else 14.dp, vertical = if (compact) 10.dp else 12.dp),
        verticalArrangement = Arrangement.spacedBy(if (compact) 6.dp else 8.dp),
    ) {
        if (title != null) Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            QText(title.uppercase(), 13.sp, t.text, FontWeight.SemiBold, tracking = 1.2f)
            detail?.let { QText(it, 12.sp, t.dim) }
        }
        content()
    }
}

@Composable
fun QSection(title: String, modifier: Modifier = Modifier, trailing: String? = null, content: @Composable ColumnScope.() -> Unit) {
    InstrumentSection(title, trailing, modifier, content)
}

/** Label left, value right in one column; `off` = muted together with its label; `unsure` adds "?". */
@Composable
fun QRow(
    label: String,
    value: String,
    extra: String? = null,
    off: Boolean = false,
    unsure: Boolean = false,
    valueColor: Color? = null,
    size: TextUnit = LocalSizes.current.m,
) {
    val t = LocalTheme.current
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        QText(label.uppercase(), (size.value - 2).sp, if (off) t.off else t.dim, FontWeight.Medium, tracking = 1f, maxLines = 1,
            modifier = Modifier.weight(1f))
        Spacer(Modifier.width(8.dp))
        QText(value + if (unsure) " ?" else "", size, valueColor ?: if (off) t.off else t.text, FontWeight.SemiBold, maxLines = 1)
        if (extra != null) {
            QText(extra, (size.value - 2).sp, t.dim, maxLines = 1, align = TextAlign.End, modifier = Modifier.widthIn(min = 60.dp))
        }
    }
}

/** A labelled big number (MASS 48 626). */
@Composable
fun QBig(label: String, value: String, unit: String = "", size: TextUnit = LocalSizes.current.xl, color: Color? = null, modifier: Modifier = Modifier) {
    val t = LocalTheme.current
    Column(modifier) {
        QLabel(label)
        Row(verticalAlignment = Alignment.Bottom) {
            QText(value, size, color ?: if (value == "—") t.dim else t.text, FontWeight.Bold, maxLines = 1)
            if (unit.isNotEmpty()) {
                Spacer(Modifier.width(4.dp))
                QText(unit, LocalSizes.current.m, t.dim, modifier = Modifier.padding(bottom = (size.value * 0.12f).dp))
            }
        }
    }
}

// ---------------------------------------------------------------- shapes

/** Parallelogram path. lean > 0: "/" (top shifted right); lean < 0: "\" (top shifted left); 0 = rectangle. */
fun slantedPath(x: Float, y: Float, w: Float, h: Float, skew: Float, lean: Int): Path = Path().apply {
    when {
        lean > 0 && skew > 0 -> { moveTo(x + skew, y); lineTo(x + w, y); lineTo(x + w - skew, y + h); lineTo(x, y + h) }
        lean < 0 && skew > 0 -> { moveTo(x, y); lineTo(x + w - skew, y); lineTo(x + w, y + h); lineTo(x + skew, y + h) }
        else -> { moveTo(x, y); lineTo(x + w, y); lineTo(x + w, y + h); lineTo(x, y + h) }
    }
    close()
}

/** Straight rectangular rail with equal clipped corners; unlike a parallelogram it never leans. */
fun chamferedPath(x: Float, y: Float, w: Float, h: Float, cut: Float): Path = Path().apply {
    val c = cut.coerceAtMost(minOf(w, h) / 2f)
    moveTo(x + c, y); lineTo(x + w - c, y); lineTo(x + w, y + c)
    lineTo(x + w, y + h - c); lineTo(x + w - c, y + h); lineTo(x + c, y + h)
    lineTo(x, y + h - c); lineTo(x, y + c); close()
}

/** Segment bar; slanted segments only for verified cockpit themes (Gatac). Not sent = dashed outlines. */
@Composable
fun QSegBar(fraction: Double?, modifier: Modifier = Modifier, segments: Int = 14, height: Dp = 10.dp, color: Color? = null) {
    val t = LocalTheme.current
    if (LocalInstrumentLayout.current == InstrumentLayout.Dials) {
        Box(modifier.fillMaxWidth(), contentAlignment = Alignment.CenterStart) {
            Canvas(Modifier.size(42.dp)) {
                val stroke = Stroke(3.dp.toPx(), cap = StrokeCap.Round)
                val inset = stroke.width
                val origin = Offset(inset, inset)
                val diameter = Size(size.width - 2 * inset, size.height - 2 * inset)
                drawArc(t.hudLine, 140f, 260f, false, origin, diameter, style = stroke)
                fraction?.let { drawArc(color ?: t.hudAccent, 140f, 260f * it.coerceIn(0.0, 1.0).toFloat(),
                    false, origin, diameter, style = stroke) }
            }
        }
        return
    }
    Canvas(modifier.fillMaxWidth().height(height)) {
        val gap = 3.dp.toPx()
        val w = ((size.width - gap * (segments - 1)) / segments).coerceAtLeast(1f)
        val skew = size.height * (if (t.verified) 0.45f else t.segmentSlant)
        val on = fraction?.let { Math.round(it * segments).toInt() } ?: 0
        for (i in 0 until segments) {
            val p = slantedPath(i * (w + gap), 0f, w, size.height, skew, 1)
            if (fraction == null) {
                drawPath(p, t.line, style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(2.dp.toPx(), 2.dp.toPx()))))
            } else {
                drawPath(p, if (i < on) (color ?: t.hudAccent) else t.hudLine.copy(alpha = 0.55f))
            }
        }
    }
}

// ---------------------------------------------------------------- glyphs (shape tells the state, never colour alone)

enum class Glyph { Triangle, Octagon, Pin, Check, Lock, Search, Link, Play }

@Composable
fun GlyphIcon(g: Glyph, color: Color, size: Dp = 16.dp, filled: Boolean = false, holeColor: Color = Color.Transparent) {
    Canvas(Modifier.size(size)) { drawGlyph(g, color, filled, holeColor) }
}

fun DrawScope.drawGlyph(g: Glyph, color: Color, filled: Boolean, holeColor: Color) {
    val w = size.width
    val h = size.height
    val sw = (w * 0.11f).coerceAtLeast(1.5f)
    when (g) {
        Glyph.Triangle -> {
            val p = Path().apply { moveTo(w / 2, h * 0.06f); lineTo(w * 0.97f, h * 0.92f); lineTo(w * 0.03f, h * 0.92f); close() }
            if (filled) drawPath(p, color) else drawPath(p, color, style = Stroke(sw))
            val mark = if (filled) holeColor else color
            drawLine(mark, Offset(w / 2, h * 0.38f), Offset(w / 2, h * 0.64f), sw)
            drawCircle(mark, sw * 0.6f, Offset(w / 2, h * 0.78f))
        }
        Glyph.Octagon -> {
            val p = Path()
            for (i in 0 until 8) {
                val a = Math.toRadians(22.5 + 45.0 * i)
                val x = w / 2 + (w / 2) * cos(a).toFloat()
                val y = h / 2 + (h / 2) * sin(a).toFloat()
                if (i == 0) p.moveTo(x, y) else p.lineTo(x, y)
            }
            p.close()
            drawPath(p, color)
            drawLine(holeColor, Offset(w / 2, h * 0.24f), Offset(w / 2, h * 0.58f), sw)
            drawCircle(holeColor, sw * 0.6f, Offset(w / 2, h * 0.74f))
        }
        Glyph.Pin -> {
            val p = Path().apply {
                moveTo(w / 2, h * 0.98f)
                cubicTo(w * 0.12f, h * 0.58f, w * 0.12f, h * 0.36f, w * 0.12f, h * 0.36f)
                cubicTo(w * 0.12f, h * 0.12f, w * 0.30f, h * 0.02f, w / 2, h * 0.02f)
                cubicTo(w * 0.70f, h * 0.02f, w * 0.88f, h * 0.12f, w * 0.88f, h * 0.36f)
                cubicTo(w * 0.88f, h * 0.36f, w * 0.88f, h * 0.58f, w / 2, h * 0.98f)
                close()
            }
            drawPath(p, color, style = Stroke(sw))
            drawCircle(color, w * 0.12f, Offset(w / 2, h * 0.36f), style = Stroke(sw))
        }
        Glyph.Check -> {
            drawCircle(color, w / 2, style = if (filled) androidx.compose.ui.graphics.drawscope.Fill else Stroke(sw))
            val c = if (filled) holeColor else color
            drawLine(c, Offset(w * 0.28f, h * 0.52f), Offset(w * 0.44f, h * 0.68f), sw)
            drawLine(c, Offset(w * 0.44f, h * 0.68f), Offset(w * 0.74f, h * 0.34f), sw)
        }
        Glyph.Lock -> {
            drawRect(color, Offset(w * 0.18f, h * 0.45f), androidx.compose.ui.geometry.Size(w * 0.64f, h * 0.5f))
            drawArc(color, 180f, 180f, false, Offset(w * 0.3f, h * 0.12f), androidx.compose.ui.geometry.Size(w * 0.4f, h * 0.6f), style = Stroke(sw))
            drawLine(color, Offset(w * 0.3f, h * 0.42f), Offset(w * 0.3f, h * 0.48f), sw)
            drawLine(color, Offset(w * 0.7f, h * 0.42f), Offset(w * 0.7f, h * 0.48f), sw)
        }
        Glyph.Search -> {
            drawCircle(color, w * 0.3f, Offset(w * 0.42f, h * 0.42f), style = Stroke(sw))
            drawLine(color, Offset(w * 0.63f, h * 0.63f), Offset(w * 0.94f, h * 0.94f), sw * 1.3f)
        }
        Glyph.Link -> {
            drawArc(color, 30f, 300f, false, Offset(w * 0.1f, h * 0.1f), androidx.compose.ui.geometry.Size(w * 0.8f, h * 0.8f), style = Stroke(sw))
            val p = Path().apply { moveTo(w * 0.80f, h * 0.10f); lineTo(w * 0.92f, h * 0.42f); lineTo(w * 0.60f, h * 0.36f); close() }
            drawPath(p, color)
        }
        Glyph.Play -> {
            drawRect(color, style = Stroke(sw))
            val p = Path().apply { moveTo(w * 0.38f, h * 0.28f); lineTo(w * 0.72f, h * 0.5f); lineTo(w * 0.38f, h * 0.72f); close() }
            drawPath(p, color)
        }
    }
}

// ---------------------------------------------------------------- annunciators

object Lamps {
    val left = listOf("pwr", "wpn", "thr", "shld", "cool")
    val right = listOf("qdrv", "radr", "prox", "hit", "misl")

    /** QDRV is printed "QTM", as in the game. */
    fun title(key: String) = if (key == "qdrv") "QTM" else key.uppercase()
}

/**
 * V3 lamp: normal = dim outline without a word; OFF = dashed outline + word; MINOR = double caution frame
 * + triangle + word; MAJOR = filled, octagon, word; FLASHING blinks down to 60 % and stays readable;
 * not sent = dotted outline. lean: -1 = "\" (left stack), +1 = "/" (right stack), only for Gatac.
 */
@Composable
fun QLamp(key: String, state: String?, lean: Int, width: Dp, height: Dp) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val s = state ?: ""
    val minor = s.startsWith("MINOR")
    val major = s.startsWith("MAJOR")
    val flash = s.endsWith("FLASHING")
    val off = s == "OFF"
    val nominal = s == "NOMINAL"
    val blink = if (flash) {
        val tr = rememberInfiniteTransition(label = "flash")
        val a by tr.animateFloat(1f, 0.6f, infiniteRepeatable(tween(500, easing = LinearEasing), RepeatMode.Reverse), label = "a")
        a
    } else 1f
    val fg = when {
        major -> t.bg
        minor -> t.caution
        nominal -> t.dim
        else -> t.text.copy(alpha = 0.85f)
    }
    Box(
        Modifier
            .width(width)
            .height(height)
            .alpha(blink)
            .drawBehind {
                val skew = if (t.slant > 0) (t.slant * 1.1f).dp.toPx() else 0f
                val p = slantedPath(0f, 0f, size.width, size.height, skew, lean)
                if (major) drawPath(p, t.alert)
                when {
                    s.isEmpty() -> drawPath(p, t.line, style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(1.dp.toPx(), 3.dp.toPx()))))
                    off -> drawPath(p, t.dim.copy(alpha = 0.7f), style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))))
                    minor -> {
                        drawPath(p, t.caution, style = Stroke(2.dp.toPx()))
                        val d = 4.dp.toPx()
                        val inner = slantedPath(d, d, size.width - 2 * d, size.height - 2 * d, skew * (size.height - 2 * d) / size.height, lean)
                        drawPath(inner, t.caution, style = Stroke(1.dp.toPx()))
                    }
                    major -> drawPath(p, t.text, style = Stroke(2.5f.dp.toPx()))
                    else -> drawPath(p, t.line, style = Stroke(1.dp.toPx()))
                }
            },
        contentAlignment = Alignment.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            if (major) GlyphIcon(Glyph.Octagon, t.bg, 14.dp, holeColor = t.alert)
            if (minor) GlyphIcon(Glyph.Triangle, t.caution, 13.dp)
            QText(Lamps.title(key), sz.m, fg, if (major || minor) FontWeight.Bold else FontWeight.SemiBold, tracking = 2f, maxLines = 1)
            val word = when {
                off -> "OFF"
                minor -> "MINOR"
                major -> "MAJOR"
                s.isEmpty() -> "—"
                else -> null
            }
            if (word != null) QText(word, 10.sp, fg, FontWeight.Bold, tracking = 1f, maxLines = 1)
            if (flash) QText("FLASH", 9.sp, fg, FontWeight.Bold, maxLines = 1)
        }
    }
}

/**
 * Two staircase stacks in the Hyun cockpit style:
 * left PWR…COOL steps right going down, tags lean "\"; right QTM…MISL steps left going down, tags lean "/".
 * Themes without a verified cockpit get two plain columns. [middle] sits between the stacks (tablet).
 */
@Composable
fun LampStairs(annunciators: Map<String, String>?, middle: (@Composable () -> Unit)? = null) {
    val t = LocalTheme.current
    val phone = LocalSizes.current.phone
    val slanted = t.slant > 0
    val step = if (slanted) (if (phone) 9.dp else 18.dp) else 0.dp
    val w = if (phone) 128.dp else 158.dp
    val h = if (phone) 32.dp else 36.dp
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
        Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Lamps.left.forEachIndexed { i, k ->
                Box(Modifier.padding(start = step * i)) { QLamp(k, annunciators?.get(k), lean = -1, width = w, height = h) }
            }
        }
        if (middle != null) {
            Box(Modifier.weight(1f).padding(horizontal = 16.dp)) { middle() }
        } else {
            Spacer(Modifier.weight(1f))
        }
        Column(verticalArrangement = Arrangement.spacedBy(7.dp), horizontalAlignment = Alignment.End) {
            Lamps.right.forEachIndexed { i, k ->
                Box(Modifier.padding(end = step * i)) { QLamp(k, annunciators?.get(k), lean = 1, width = w, height = h) }
            }
        }
    }
}

/**
 * Compact cockpit lamp. Unlike [QLamp], this deliberately carries no explanatory MINOR / MAJOR prose:
 * it mirrors the row printed above the game's MFDs. Colour, fill, double outline and blinking carry the
 * state, while the permanent abbreviation keeps it readable for colour-blind pilots.
 */
@Composable
private fun CockpitLamp(key: String, state: String?, lean: Int, modifier: Modifier = Modifier) {
    val t = LocalTheme.current
    val s = state.orEmpty()
    val minor = s.startsWith("MINOR")
    val major = s.startsWith("MAJOR")
    val flash = s.endsWith("FLASHING")
    val active = minor || major
    val signal = if (major) t.alert else t.caution
    val available = s.isNotEmpty() && s != "OFF"
    val blink = if (flash) {
        val tr = rememberInfiniteTransition(label = "cockpit-lamp")
        val a by tr.animateFloat(1f, 0.48f, infiniteRepeatable(tween(320, easing = LinearEasing), RepeatMode.Reverse), label = "lamp-alpha")
        a
    } else 1f

    Box(
        modifier
            .height(if (LocalSizes.current.phone) 29.dp else 34.dp)
            .alpha(blink)
            .drawBehind {
                val cut = 5.dp.toPx()
                val p = chamferedPath(0f, 0f, size.width, size.height, cut)
                if (active) drawPath(p, signal.copy(alpha = if (major) 0.86f else 0.78f))
                drawPath(p, t.lamp.copy(alpha = if (available) 0.94f else 0.28f), style = Stroke((if (active) 2f else 1.3f).dp.toPx()))
                if (active) {
                    val d = 3.5.dp.toPx()
                    val inner = chamferedPath(d, d, size.width - d * 2, size.height - d * 2, cut * 0.62f)
                    drawPath(inner, t.bg.copy(alpha = 0.46f), style = Stroke(0.8.dp.toPx()))
                }
            },
        contentAlignment = Alignment.Center,
    ) {
        QText(
            Lamps.title(key),
            if (LocalSizes.current.phone) 11.sp else 13.sp,
            if (active) t.bg else if (available) t.lamp else t.dim,
            if (active) FontWeight.Bold else FontWeight.SemiBold,
            tracking = if (LocalSizes.current.phone) 0.8f else 1.3f,
            maxLines = 1,
        )
    }
}

@Composable
private fun CockpitLampGroup(keys: List<String>, annunciators: Map<String, String>?, lean: Int, modifier: Modifier = Modifier) {
    Row(modifier, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        keys.forEach { key ->
            CockpitLamp(key, annunciators?.get(key), lean, Modifier.weight(1f))
        }
    }
}

/** The two five-lamp banks from the current Star Citizen cockpit, kept visible on every telemetry page. */
@Composable
fun AlertLine(annunciators: Map<String, String>?) {
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        if (maxWidth < 720.dp) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                CockpitLampGroup(Lamps.left, annunciators, lean = -1, modifier = Modifier.fillMaxWidth())
                CockpitLampGroup(Lamps.right, annunciators, lean = 1, modifier = Modifier.fillMaxWidth())
            }
        } else {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(22.dp)) {
                CockpitLampGroup(Lamps.left, annunciators, lean = -1, modifier = Modifier.weight(1f))
                CockpitLampGroup(Lamps.right, annunciators, lean = 1, modifier = Modifier.weight(1f))
            }
        }
    }
}

/** "LAST SIGNATURES" row for recent scanner objects. */
@Composable
fun SignatureStrip(history: List<ScanPayload>, demo: Boolean) = Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    // phone: the label on its own line, so the signatures themselves start at the left edge
    val title = stringResource(R.string.last_signatures) + if (demo) " · " + stringResource(R.string.demo_short) else ""
    val unknown = stringResource(R.string.unknown)
    if (sz.phone) QLabel(title)
    Row(
        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(22.dp),
    ) {
        if (!sz.phone) QLabel(title)
        if (history.isEmpty()) QText("—", sz.m, t.dim)
        history.take(5).forEach { s ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                GlyphIcon(Glyph.Pin, t.dim, 15.dp)
                QText(Fmt.num(s.value.toDouble()), (sz.l.value * 0.72f).sp, if (s.status == "unknown") t.dim else t.text, FontWeight.Bold, maxLines = 1)
                val what = if (s.status == "unknown") unknown else s.candidates.firstOrNull()?.let { "${it.name} ×${it.count}" } ?: s.headline
                QText((if (s.status == "near") "≈ " else "") + what, sz.m, t.dim, maxLines = 1)
            }
        }
    }
}

// ---------------------------------------------------------------- layout helpers

/** Non-lazy grid for short lists inside scrolling pages. */
@Composable
fun <T> SimpleGrid(items: List<T>, columns: Int, hSpacing: Dp = 18.dp, vSpacing: Dp = 8.dp, cell: @Composable (T) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(vSpacing)) {
        items.chunked(columns.coerceAtLeast(1)).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(hSpacing)) {
                row.forEach { Box(Modifier.weight(1f)) { cell(it) } }
                repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

/** Word chip: the selected/present one is boxed (shape), the rest plain (word only). */
@Composable
fun WordChip(text: String, selected: Boolean, dashed: Boolean = false) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val shape = RoundedCornerShape(6.dp)
    Box(
        Modifier.background(if (selected) t.hudAccent.copy(alpha = 0.14f) else Color.Transparent, shape)
            .drawBehind {
                if (dashed && !selected) drawRoundRect(t.dim, cornerRadius = androidx.compose.ui.geometry.CornerRadius(6.dp.toPx()),
                    style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))))
            }.border(if (selected) 1.dp else 0.dp, if (selected) t.hudAccent else Color.Transparent, shape)
            .padding(horizontal = 12.dp, vertical = 6.dp),
    ) {
        QText(text.uppercase(), sz.m, if (selected) t.text else t.dim, FontWeight.SemiBold, tracking = 2f, maxLines = 1)
    }
}

// ---------------------------------------------------------------- pilot strip

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PilotStrip(actor: ActorFrame?) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val v = actor?.vitals
    val st = actor?.state
    val env = actor?.environment
    val trailing = listOfNotNull(st?.seatDisplay, st?.crewRole?.let { Fmt.words(it) }).joinToString(" · ")
    QSection(stringResource(R.string.pilot), trailing = trailing) {
        @Composable
        fun vital(name: String, g: Gauge?) {
            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                QLabel(name)
                val f = g?.fraction
                Row(verticalAlignment = Alignment.Bottom) {
                    QText(f?.let { "${Math.round(it * 100)}" } ?: "—", (sz.l.value * 1.25f).sp,
                        if ((f ?: 1.0) < 0.25) t.caution else t.text, FontWeight.Bold, maxLines = 1)
                    QText(" %", sz.s, t.dim, modifier = Modifier.padding(bottom = 6.dp))
                    if ((f ?: 1.0) < 0.25) QText("  " + stringResource(R.string.low), sz.s, t.caution, FontWeight.Bold, modifier = Modifier.padding(bottom = 6.dp))
                }
                QSegBar(f, segments = 12, height = 9.dp)
                val d = if ((g?.max ?: 2.0) < 2) 1 else 0
                QText("${Fmt.num(g?.current, d)} / ${Fmt.num(g?.max, d)}", sz.s, t.dim)
            }
        }
        @Composable
        fun cell(l: String, value: String, unit: String = "") {
            Column(Modifier.widthIn(min = 92.dp)) {
                QLabel(l)
                Row(verticalAlignment = Alignment.Bottom) {
                    QText(value, (sz.l.value * 0.8f).sp, if (value == "—") t.dim else t.text, FontWeight.SemiBold, maxLines = 1)
                    if (unit.isNotEmpty()) QText(" $unit", sz.s, t.dim, modifier = Modifier.padding(bottom = 3.dp))
                }
            }
        }
        val vitals = listOf<Pair<String, Gauge?>>(stringResource(R.string.health) to v?.health, stringResource(R.string.oxygen) to v?.oxygen,
            stringResource(R.string.food) to v?.hunger, stringResource(R.string.water) to v?.thirst)
        val small: @Composable () -> Unit = {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                cell(stringResource(R.string.pulse), Fmt.num(v?.heartRate), "bpm")
                cell(stringResource(R.string.body_temp_short), Fmt.num(v?.bodyTemperature?.current, 1), "°C")
                cell(stringResource(R.string.pressure), Fmt.num(v?.pressure, 2))
                cell(stringResource(R.string.radiation), Fmt.num(env?.ambientRadiationRate, 3))
                cell(stringResource(R.string.outside), Fmt.num(env?.externalTemperature, 0), "°C")
                cell(stringResource(R.string.air), env?.breathableAtmosphere?.let { stringResource(if (it) R.string.breathable else R.string.not_breathable) } ?: "—")
                cell("aUEC", Fmt.int(st?.uecBalance))
            }
        }
        if (sz.phone) {
            SimpleGrid(vitals, 2) { vital(it.first, it.second) }
            Spacer(Modifier.height(6.dp))
            small()
        } else {
            Row(horizontalArrangement = Arrangement.spacedBy(28.dp)) {
                Box(Modifier.widthIn(max = 520.dp).weight(1f)) { SimpleGrid(vitals, 4, hSpacing = 20.dp) { vital(it.first, it.second) } }
                Box(Modifier.weight(1f)) { small() }
            }
        }
    }
}

// ---------------------------------------------------------------- pult buttons

@Composable
fun controlGroupLabel(group: String): String = when (group) {
    "Flight" -> stringResource(R.string.control_group_flight)
    "Systems" -> stringResource(R.string.control_group_systems)
    "Power" -> stringResource(R.string.control_group_power)
    "Combat" -> stringResource(R.string.control_group_combat)
    "Emotes" -> stringResource(R.string.control_group_emotes)
    else -> group
}

@Composable
fun controlButtonLabel(b: ControlButton): String = when (b.action) {
    "v_toggle_landing_system" -> stringResource(R.string.control_landing_gear)
    "v_vtol_toggle" -> stringResource(R.string.control_vtol)
    "v_lights" -> stringResource(R.string.control_lights)
    "v_ifcs_toggle_esp" -> stringResource(R.string.control_esp)
    "v_ifcs_speed_limiter_toggle" -> stringResource(R.string.control_speed_limiter)
    "v_ifcs_vector_decoupling_toggle" -> stringResource(R.string.control_coupled)
    "v_set_quantum_mode", "v_toggle_quantum_mode" -> stringResource(R.string.control_quantum_mode)
    "v_toggle_qdrive_engagement" -> stringResource(R.string.control_quantum_jump)
    "v_flightready" -> stringResource(R.string.control_flight_ready)
    "v_power_toggle" -> stringResource(R.string.control_power)
    "v_power_toggle_shields" -> stringResource(R.string.control_shields)
    "v_power_toggle_thrusters" -> stringResource(R.string.control_engines)
    "v_power_toggle_weapons" -> stringResource(R.string.control_weapons_power)
    "v_toggle_all_doors" -> stringResource(R.string.control_doors)
    "v_open_all_doors" -> stringResource(R.string.control_open_doors)
    "v_close_all_doors" -> stringResource(R.string.control_close_doors)
    "v_toggle_all_doorlocks" -> stringResource(R.string.control_lock_unlock)
    "v_lock_all_doors" -> stringResource(R.string.control_lock_doors)
    "v_unlock_all_doors" -> stringResource(R.string.control_unlock_doors)
    "v_weapon_countermeasure_decoy_launch" -> stringResource(R.string.control_decoy)
    "v_weapon_countermeasure_noise_launch" -> stringResource(R.string.control_noise)
    "v_weapon_gimbals_state_toggle" -> stringResource(R.string.control_gimbal_lock)
    "v_weapon_preset_next" -> stringResource(R.string.control_next_weapon_group)
    "v_weapon_preset_prev" -> stringResource(R.string.control_previous_weapon_group)
    "v_set_flight_mode" -> stringResource(R.string.live_flight)
    "v_set_guns_mode" -> stringResource(R.string.live_guns)
    "v_set_mining_mode" -> stringResource(R.string.live_mining)
    "v_set_salvage_mode" -> stringResource(R.string.live_salvage)
    "v_set_refuel_mode" -> stringResource(R.string.live_refuel)
    "v_set_scan_mode" -> stringResource(R.string.live_scan)
    "v_toggle_scan_mode" -> stringResource(R.string.control_scan_mode)
    "v_invoke_ping" -> stringResource(R.string.control_ping)
    "v_engineering_assignment_weapons_increase" -> stringResource(R.string.control_power_weapons_add)
    "v_engineering_assignment_weapons_decrease" -> stringResource(R.string.control_power_weapons_remove)
    "v_engineering_assignment_engine_increase" -> stringResource(R.string.control_power_engines_add)
    "v_engineering_assignment_engine_decrease" -> stringResource(R.string.control_power_engines_remove)
    "v_engineering_assignment_shields_increase" -> stringResource(R.string.control_power_shields_add)
    "v_engineering_assignment_shields_decrease" -> stringResource(R.string.control_power_shields_remove)
    "v_engineering_assignment_reset" -> stringResource(R.string.control_power_balance)
    "mobiglas" -> stringResource(R.string.cmd_mobiglas)
    "toggleEquipHelmet" -> stringResource(R.string.cmd_toggleequiphelmet)
    "toggle_flashlight" -> stringResource(R.string.cmd_toggle_flashlight)
    "v_starmap" -> stringResource(R.string.cmd_v_starmap)
    "visor_wipe" -> stringResource(R.string.cmd_visor_wipe)
    "pc_pit_inventory" -> stringResource(R.string.cmd_pc_pit_inventory)
    "emote_angry" -> stringResource(R.string.cmd_emote_angry)
    "emote_atease" -> stringResource(R.string.cmd_emote_atease)
    "emote_attention" -> stringResource(R.string.cmd_emote_attention)
    "emote_blah" -> stringResource(R.string.cmd_emote_blah)
    "emote_bored" -> stringResource(R.string.cmd_emote_bored)
    "emote_bow" -> stringResource(R.string.cmd_emote_bow)
    "emote_burp" -> stringResource(R.string.cmd_emote_burp)
    "emote_chicken" -> stringResource(R.string.cmd_emote_chicken)
    "emote_cry" -> stringResource(R.string.cmd_emote_cry)
    "emote_failure" -> stringResource(R.string.cmd_emote_failure)
    "emote_flex" -> stringResource(R.string.cmd_emote_flex)
    "emote_flirt" -> stringResource(R.string.cmd_emote_flirt)
    "emote_gasp" -> stringResource(R.string.cmd_emote_gasp)
    "emote_gloat" -> stringResource(R.string.cmd_emote_gloat)
    "emote_greet" -> stringResource(R.string.cmd_emote_greet)
    "emote_launch" -> stringResource(R.string.cmd_emote_launch)
    "emote_rude" -> stringResource(R.string.cmd_emote_rude)
    "emote_sleep" -> stringResource(R.string.cmd_emote_sleep)
    "emote_smell" -> stringResource(R.string.cmd_emote_smell)
    "emote_taunt" -> stringResource(R.string.cmd_emote_taunt)
    "emote_threaten" -> stringResource(R.string.cmd_emote_threaten)
    "emote_whistle" -> stringResource(R.string.cmd_emote_whistle)
    "foip_cyclechannel" -> stringResource(R.string.cmd_foip_cyclechannel)
    "foip_viewownplayer" -> stringResource(R.string.cmd_foip_viewownplayer)
    "headtrack_enabled" -> stringResource(R.string.cmd_headtrack_enabled)
    "headtrack_recenter_device" -> stringResource(R.string.cmd_headtrack_recenter_device)
    "hmd_recenter" -> stringResource(R.string.cmd_hmd_recenter)
    "hmd_theater_mode_toggle" -> stringResource(R.string.cmd_hmd_theater_mode_toggle)
    "hmd_toggle" -> stringResource(R.string.cmd_hmd_toggle)
    "v_enter_remote_turret_1" -> stringResource(R.string.cmd_v_enter_remote_turret_1)
    "v_enter_remote_turret_2" -> stringResource(R.string.cmd_v_enter_remote_turret_2)
    "v_enter_remote_turret_3" -> stringResource(R.string.cmd_v_enter_remote_turret_3)
    "v_light_amplification_toggle" -> stringResource(R.string.cmd_v_light_amplification_toggle)
    "v_lock_all_ports" -> stringResource(R.string.cmd_v_lock_all_ports)
    "v_unlock_all_ports" -> stringResource(R.string.cmd_v_unlock_all_ports)
    "v_toggle_docking_request" -> stringResource(R.string.cmd_v_toggle_docking_request)
    "v_mining_use_consumable1" -> stringResource(R.string.cmd_v_mining_use_consumable1)
    "v_mining_use_consumable2" -> stringResource(R.string.cmd_v_mining_use_consumable2)
    "v_mining_use_consumable3" -> stringResource(R.string.cmd_v_mining_use_consumable3)
    "v_mining_use_permanent_modifier" -> stringResource(R.string.cmd_v_mining_use_permanent_modifier)
    "v_toggle_mining_laser_type" -> stringResource(R.string.cmd_v_toggle_mining_laser_type)
    "v_atc_loading_area_request" -> stringResource(R.string.cmd_v_atc_loading_area_request)
    "v_atc_request" -> stringResource(R.string.cmd_v_atc_request)
    "v_flight_advanced_hud_toggle" -> stringResource(R.string.cmd_v_flight_advanced_hud_toggle)
    "v_ifcs_command_toggle" -> stringResource(R.string.cmd_v_ifcs_command_toggle)
    "v_ifcs_core_toggle" -> stringResource(R.string.cmd_v_ifcs_core_toggle)
    "v_ifcs_gravity_compensation_toggle" -> stringResource(R.string.cmd_v_ifcs_gravity_compensation_toggle)
    "v_ifcs_proximity_assist_toggle" -> stringResource(R.string.cmd_v_ifcs_proximity_assist_toggle)
    "v_ifcs_reset_gmeter_max" -> stringResource(R.string.cmd_v_ifcs_reset_gmeter_max)
    "v_ifcs_speed_limiter_down" -> stringResource(R.string.cmd_v_ifcs_speed_limiter_down)
    "v_ifcs_speed_limiter_up" -> stringResource(R.string.cmd_v_ifcs_speed_limiter_up)
    "v_ifcs_stability_toggle" -> stringResource(R.string.cmd_v_ifcs_stability_toggle)
    "v_ifcs_throttle_set_normal" -> stringResource(R.string.cmd_v_ifcs_throttle_set_normal)
    "v_ifcs_throttle_set_sticky" -> stringResource(R.string.cmd_v_ifcs_throttle_set_sticky)
    "v_ifcs_toggle_gforce_safety" -> stringResource(R.string.cmd_v_ifcs_toggle_gforce_safety)
    "v_ifcs_wind_compensation_toggle" -> stringResource(R.string.cmd_v_ifcs_wind_compensation_toggle)
    "v_transform_deploy" -> stringResource(R.string.cmd_v_transform_deploy)
    "v_transform_retract" -> stringResource(R.string.cmd_v_transform_retract)
    "tractor_beam_vehicle_decrease_distance" -> stringResource(R.string.cmd_tractor_beam_vehicle_decrease_distance)
    "tractor_beam_vehicle_increase_distance" -> stringResource(R.string.cmd_tractor_beam_vehicle_increase_distance)
    "v_salvage_cycle_modifiers_focused" -> stringResource(R.string.cmd_v_salvage_cycle_modifiers_focused)
    "v_salvage_cycle_modifiers_left" -> stringResource(R.string.cmd_v_salvage_cycle_modifiers_left)
    "v_salvage_cycle_modifiers_right" -> stringResource(R.string.cmd_v_salvage_cycle_modifiers_right)
    "v_salvage_cycle_modifiers_structural" -> stringResource(R.string.cmd_v_salvage_cycle_modifiers_structural)
    "v_salvage_decrease_beam_spacing" -> stringResource(R.string.cmd_v_salvage_decrease_beam_spacing)
    "v_salvage_focus_all_heads" -> stringResource(R.string.cmd_v_salvage_focus_all_heads)
    "v_salvage_focus_disintegrate" -> stringResource(R.string.cmd_v_salvage_focus_disintegrate)
    "v_salvage_focus_fracture" -> stringResource(R.string.cmd_v_salvage_focus_fracture)
    "v_salvage_focus_left" -> stringResource(R.string.cmd_v_salvage_focus_left)
    "v_salvage_focus_right" -> stringResource(R.string.cmd_v_salvage_focus_right)
    "v_salvage_increase_beam_spacing" -> stringResource(R.string.cmd_v_salvage_increase_beam_spacing)
    "v_salvage_reset_gimbal" -> stringResource(R.string.cmd_v_salvage_reset_gimbal)
    "v_salvage_toggle_beam_spacing_axis" -> stringResource(R.string.cmd_v_salvage_toggle_beam_spacing_axis)
    "v_salvage_toggle_gimbal_mode" -> stringResource(R.string.cmd_v_salvage_toggle_gimbal_mode)
    "v_dec_scan_focus_level" -> stringResource(R.string.cmd_v_dec_scan_focus_level)
    "v_inc_scan_focus_level" -> stringResource(R.string.cmd_v_inc_scan_focus_level)
    "v_scanning_trigger_scan" -> stringResource(R.string.cmd_v_scanning_trigger_scan)
    "v_target_hail" -> stringResource(R.string.cmd_v_target_hail)
    "v_weapon_pip_combination_type_toggle" -> stringResource(R.string.cmd_v_weapon_pip_combination_type_toggle)
    "v_weapon_pip_fade_toggle" -> stringResource(R.string.cmd_v_weapon_pip_fade_toggle)
    "v_weapon_pip_prec_line_toggle" -> stringResource(R.string.cmd_v_weapon_pip_prec_line_toggle)
    "v_weapon_pip_toggle_lead_lag" -> stringResource(R.string.cmd_v_weapon_pip_toggle_lead_lag)
    "v_weapon_staggered_fire_toggle" -> stringResource(R.string.cmd_v_weapon_staggered_fire_toggle)
    "v_weapon_ui_scale_toggle" -> stringResource(R.string.cmd_v_weapon_ui_scale_toggle)
    "emote_wave" -> stringResource(R.string.control_emote_wave)
    "emote_salute" -> stringResource(R.string.control_emote_salute)
    "emote_agree" -> stringResource(R.string.control_emote_agree)
    "emote_disagree" -> stringResource(R.string.control_emote_disagree)
    "emote_point" -> stringResource(R.string.control_emote_point)
    "emote_come" -> stringResource(R.string.control_emote_come)
    "emote_cheer" -> stringResource(R.string.control_emote_cheer)
    "emote_clap" -> stringResource(R.string.control_emote_clap)
    "emote_laugh" -> stringResource(R.string.control_emote_laugh)
    "emote_dance" -> stringResource(R.string.control_emote_dance)
    "emote_sit" -> stringResource(R.string.control_emote_sit)
    "emote_wait" -> stringResource(R.string.control_emote_wait)
    else -> b.label
}

/**
 * Outline of a key on the cockpit: solid when it can be pressed, dashed when it cannot (no binding, control off on
 * the PC, not connected). The state shows in the shape, never in colour alone.
 */
fun DrawScope.drawControlOutline(t: UiTheme, usable: Boolean, dashed: Boolean = !usable, radius: Dp = 7.dp) {
    val sw = (if (usable) 1.5f else 1f).dp.toPx()
    val col = if (usable) t.hudAccent.copy(alpha = 0.80f) else t.hudLine
    val eff = if (dashed) PathEffect.dashPathEffect(floatArrayOf(5.dp.toPx(), 4.dp.toPx())) else null
    drawRoundRect(col, topLeft = Offset(sw / 2, sw / 2), size = Size(size.width - sw, size.height - sw),
        cornerRadius = androidx.compose.ui.geometry.CornerRadius(radius.toPx()), style = Stroke(sw, pathEffect = eff))
}

/** One tap = one command message; the PC presses the bound key once or refuses (word + dashed shape). */
@Composable
fun QControl(state: AppState, b: ControlButton, allowed: Boolean, hint: String?, modifier: Modifier = Modifier) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val usable = allowed && b.bound
    val shape = RoundedCornerShape(7.dp)
    Column(
        modifier
            .fillMaxWidth()
            .heightIn(min = 64.dp)
            .background(if (usable) t.hudPanelRaised.copy(alpha = 0.72f) else t.hudBg.copy(alpha = 0.35f), shape)
            .drawBehind { drawControlOutline(t, usable, dashed = !b.bound) }
            .clickable(enabled = usable, interactionSource = remember { MutableInteractionSource() }, indication = null) { state.send(b.action) }
            .padding(horizontal = 12.dp, vertical = 9.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        QText(controlButtonLabel(b).uppercase(), (sz.m.value + 1).sp, if (usable) t.text else t.dim, FontWeight.Bold, tracking = 1.2f, maxLines = 2)
        QText(if (b.bound) b.binding + if (b.source == "default") " · " + stringResource(R.string.default_binding) else "" else stringResource(R.string.no_key_bound),
            sz.s, t.dim, maxLines = 1)
        if (hint != null) QText(stringResource(R.string.hint_now, hint), sz.s, t.text, FontWeight.SemiBold, maxLines = 1)
    }
}

/** Key text of a catalogue button: its binding, or "not bound in game"; null button = PC has not sent the list yet. */
@Composable
private fun keyText(b: ControlButton?) = when {
    b == null -> stringResource(R.string.waiting_for_pc)
    b.bound && b.binding.isNotEmpty() -> b.binding
    else -> stringResource(R.string.not_bound_in_game)
}

/** A button with the app's short label and the game's key under it (one tap = one command = one key). */
@Composable
fun QKeyButton(state: AppState, b: ControlButton?, label: String, modifier: Modifier = Modifier) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val usable = (state.controls?.allowed ?: false) && b?.bound == true
    val shape = RoundedCornerShape(7.dp)
    Column(
        modifier
            .fillMaxWidth()
            .heightIn(min = 52.dp)
            .background(if (usable) t.hudPanelRaised.copy(alpha = 0.72f) else t.hudBg.copy(alpha = 0.35f), shape)
            .drawBehind {
                val sw = (if (usable) 1.5f else 1f).dp.toPx()
                val eff = if (b?.bound == true) null else PathEffect.dashPathEffect(floatArrayOf(5.dp.toPx(), 4.dp.toPx()))
                drawRoundRect(if (usable) t.hudAccent.copy(alpha = 0.80f) else t.hudLine, topLeft = Offset(sw / 2, sw / 2),
                    size = androidx.compose.ui.geometry.Size(size.width - sw, size.height - sw),
                    cornerRadius = androidx.compose.ui.geometry.CornerRadius(7.dp.toPx()), style = Stroke(sw, pathEffect = eff))
            }
            .clickable(enabled = usable, interactionSource = remember { MutableInteractionSource() }, indication = null) { b?.let { state.send(it.action) } }
            .padding(horizontal = 10.dp, vertical = 7.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        QText(label.uppercase(), sz.m, if (usable) t.text else t.dim, FontWeight.Bold, tracking = 0.8f, maxLines = 1)
        QText(keyText(b), sz.s, t.dim, maxLines = 1)
    }
}

/** Chosen buttons of one catalogue group in a given order: (action, app short label). */
@Composable
fun QControlRow(state: AppState, group: String, actions: List<Pair<String, String>>, columns: Int) {
    val buttons = state.controls?.groups?.firstOrNull { it.name == group }?.buttons ?: emptyList()
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SimpleGrid(actions, columns, hSpacing = 10.dp, vSpacing = 8.dp) { (action, label) ->
            QKeyButton(state, buttons.firstOrNull { it.action == action }, label)
        }
        ControlStatus(state)
    }
}

/**
 * One switch with mutually exclusive positions (Scrape | Fracture | Disintegrate; Fracture | Extraction).
 * The active position comes from the GAME SCREEN (what the PC read), never from what was tapped; it is a filled
 * block with the word "on screen" and is not clickable. Tapping another one = one command = one key.
 */
@Composable
fun ModeSwitch(state: AppState, group: String, positions: List<Triple<String, String, String>>, active: String?, large: Boolean = false,
               notes: Map<String, String> = emptyMap()) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val buttons = state.controls?.groups?.firstOrNull { it.name == group }?.buttons ?: emptyList()
    val allowed = state.controls?.allowed ?: false
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        val shape = CutCornerShape(topEnd = 6.dp)
        Row(Modifier.fillMaxWidth().background(t.hudBg.copy(alpha = 0.38f), shape).border(1.dp, t.hudLine, shape)
            .padding(3.dp)) {
            positions.forEach { (label, action, id) ->
                val b = buttons.firstOrNull { it.action == action }
                val on = active == id
                val usable = allowed && b?.bound == true && !on && action.isNotEmpty()
                Column(
                    Modifier.weight(1f).heightIn(min = if (large) 96.dp else 52.dp)
                        .background(if (on) t.hudAccent else Color.Transparent, RoundedCornerShape(6.dp))
                        .clickable(enabled = usable, interactionSource = remember { MutableInteractionSource() }, indication = null) { state.send(action) }
                        .padding(horizontal = 6.dp, vertical = 7.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    QText(label.uppercase(), if (sz.phone) 13.sp else if (large) (sz.l.value * 0.7f).sp else sz.m, if (on) t.bg else if (usable) t.text else t.dim, if (on) FontWeight.Bold else FontWeight.SemiBold, tracking = .4f, maxLines = 2)
                    QText(if (on) stringResource(R.string.on_screen) else notes[id] ?: keyText(b), sz.s, if (on) t.bg else t.dim, maxLines = 1)
                }
            }
        }
        if (active == null) QText(stringResource(R.string.mode_not_read), sz.s, t.dim)
    }
}

@Composable
fun ControlStatus(state: AppState) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val cat = state.controls
    if (cat != null && !cat.allowed) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            GlyphIcon(Glyph.Lock, t.caution, 14.dp)
            QText(stringResource(R.string.control_off_on_pc), sz.s, t.caution, FontWeight.SemiBold)
        }
    }
}

/** Current state from telemetry, shown as a hint only (the button never decides by it). */
@Composable
fun controlHint(state: AppState, key: String?): String? {
    if (key.isNullOrEmpty()) return null
    val tel = state.telemetry ?: return null
    val v = tel.vehicle
    val s = v?.flight?.settings
    val p = v?.power ?: emptyMap()
    val res = androidx.compose.ui.platform.LocalContext.current.resources
    fun on(b: Boolean?) = b?.let { res.getString(if (it) R.string.hint_on else R.string.hint_off) }
    fun pw(k: String) = p[k] ?: p[Setting.snake(k)]
    return when (key) {
        "gear" -> v?.flight?.state?.gear?.let { deployment(it) }
        "vtol" -> v?.flight?.state?.vtol?.let { deployment(it) }
        "lights" -> on(v?.lightsEnabled)
        "esp" -> on(Setting.isOn(Setting.lookup(s, "ifcsEsp")))
        "limiter" -> on(Setting.isOn(Setting.lookup(s, "ifcsSpeedLimiter")))
        "coupled" -> Setting.isOn(Setting.lookup(s, "ifcsCoupled"))?.let { if (it) "coupled" else "decoupled" }
        "power" -> on(pw("powerplants"))
        "shields" -> on(pw("shieldGenerators"))
        "engines" -> on(pw("engines"))
        "weapons_power" -> on(pw("weapons"))
        "doors" -> v?.doors?.openState?.let { Fmt.words(it) }
        "locks" -> v?.doors?.lockState?.let { Fmt.words(it) }
        "decoy" -> tel.frames?.weapons?.countermeasures?.firstOrNull { it.type == "DECOY" }?.amount?.let { res.getString(R.string.hint_left, it) }
        "noise" -> tel.frames?.weapons?.countermeasures?.firstOrNull { it.type == "NOISE" }?.amount?.let { res.getString(R.string.hint_left, it) }
        "gimbal" -> (tel.frames?.weapons?.settings?.let { it["gimbalsLocked"] ?: it["gimbals_locked"] })?.let {
            res.getString(if (it) R.string.hint_gimbal_locked else R.string.hint_gimballed)
        }
        else -> null
    }
}

/** Plain text button (no box) for headers and settings. */
@Composable
fun TextButtonQ(text: String, onClick: () -> Unit, color: Color? = null, boxed: Boolean = true) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val shape = CutCornerShape(topEnd = 6.dp)
    Box(
        Modifier.background(if (boxed) t.hudPanelRaised.copy(alpha = 0.72f) else Color.Transparent, shape)
            .defaultMinSize(minHeight = 40.dp)
            .border(if (boxed) 1.dp else 0.dp, if (boxed) t.hudLine else Color.Transparent, shape)
            .clickable(onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 9.dp),
        contentAlignment = Alignment.Center,
    ) {
        QText(text.uppercase(), sz.s, color ?: t.text, FontWeight.Bold, tracking = 1.6f, maxLines = 1)
    }
}
