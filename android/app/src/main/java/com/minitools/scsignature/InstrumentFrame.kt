package com.minitools.scsignature

import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp

/** Panel edges and mounting details stay outside the control and text area. */
internal fun Modifier.instrumentFrame(t: UiTheme) = drawWithCache {
    val w = size.width
    val h = size.height
    val u = 1.dp.toPx()
    val maker = t.spec.id
    val frame = Path().apply {
        when (maker) {
            "esperia" -> {
                moveTo(0f, 18 * u)
                lineTo(18 * u, 0f)
                lineTo(w - 42 * u, 0f)
                lineTo(w - 32 * u, 5 * u)
                lineTo(w - 10 * u, 5 * u)
                lineTo(w, 15 * u)
                lineTo(w, h - 19 * u)
                lineTo(w - 21 * u, h)
                lineTo(8 * u, h)
                lineTo(0f, h - 8 * u)
            }
            "drake" -> {
                moveTo(5 * u, 0f)
                lineTo(w - 5 * u, 0f)
                lineTo(w, 5 * u)
                lineTo(w, h - 5 * u)
                lineTo(w - 5 * u, h)
                lineTo(5 * u, h)
                lineTo(0f, h - 5 * u)
                lineTo(0f, 5 * u)
            }
            "anvil" -> {
                moveTo(0f, 0f)
                lineTo(w - 12 * u, 0f)
                lineTo(w - 12 * u, 4 * u)
                lineTo(w, 4 * u)
                lineTo(w, h)
                lineTo(12 * u, h)
                lineTo(12 * u, h - 4 * u)
                lineTo(0f, h - 4 * u)
            }
            "rsi" -> {
                moveTo(8 * u, 0f)
                lineTo(w - 8 * u, 0f)
                quadraticTo(w, 0f, w, 8 * u)
                lineTo(w, h - 8 * u)
                quadraticTo(w, h, w - 8 * u, h)
                lineTo(8 * u, h)
                quadraticTo(0f, h, 0f, h - 8 * u)
                lineTo(0f, 8 * u)
                quadraticTo(0f, 0f, 8 * u, 0f)
            }
            "crusader" -> {
                moveTo(0f, 3 * u)
                lineTo(w - 39 * u, 3 * u)
                lineTo(w - 24 * u, 0f)
                lineTo(w, 0f)
                lineTo(w, h - 10 * u)
                lineTo(w - 27 * u, h)
                lineTo(0f, h)
            }
            else -> {
                moveTo(0f, 0f)
                lineTo(w, 0f)
                lineTo(w, h)
                lineTo(0f, h)
            }
        }
        close()
    }
    val border = t.frameInk.copy(alpha = if (maker == "drake" || maker == "misc") .72f else .48f)
    val wash = Brush.linearGradient(listOf(t.accent.copy(alpha = .12f), t.accent.copy(alpha = 0f)),
        Offset.Zero, Offset(w * .64f, h))
    onDrawBehind {
        drawPath(frame, t.hudPanel)
        if (maker == "esperia" || maker == "crusader") drawPath(frame, wash)
        if (maker != "default") drawPath(frame, border, style = Stroke(u))
        when (maker) {
            "esperia" -> {
                drawLine(t.accent, Offset(1 * u, 19 * u), Offset(18 * u, 2 * u), 2 * u)
                drawLine(t.accent, Offset(18 * u, 2 * u), Offset(52 * u, 2 * u), 2 * u)
                drawLine(border, Offset(w - 32 * u, h - 2 * u), Offset(w - 4 * u, h - 26 * u), 2 * u)
            }
            "drake" -> {
                repeat(5) { i ->
                    val x = w - (14 + i * 6) * u
                    drawLine(t.accent.copy(alpha = .72f), Offset(x, 2 * u), Offset(x - 3 * u, 6 * u), 2 * u)
                }
                for (x in listOf(5 * u, w - 5 * u)) drawCircle(border, 1.7f * u, Offset(x, h - 5 * u))
            }
            "anvil" -> {
                for (x in listOf(3 * u, w - 3 * u)) {
                    val sign = if (x < w / 2) 1 else -1
                    val y = if (sign > 0) 3 * u else h - 3 * u
                    drawLine(t.accent, Offset(x, y), Offset(x + sign * 20 * u, y), 2 * u)
                    drawLine(t.accent, Offset(x, y), Offset(x, y + sign * 9 * u), 2 * u)
                }
            }
            "rsi" -> {
                drawLine(border, Offset(12 * u, 3 * u), Offset(w - 12 * u, 3 * u), u)
                drawLine(t.frameInk, Offset(14 * u, 3 * u), Offset(46 * u, 3 * u), 2 * u)
            }
            "crusader" -> {
                drawLine(t.accent, Offset(w - 41 * u, h - 2 * u), Offset(w - 2 * u, h - 16 * u), 2 * u)
                drawLine(border, Offset(w - 51 * u, h - 2 * u), Offset(w - 2 * u, h - 20 * u), u)
            }
            "misc" -> {
                drawLine(border, Offset(4 * u, 3 * u), Offset(4 * u, h - 3 * u), 1.5f * u)
                repeat(3) { i ->
                    val y = h - (7 + 4 * i) * u
                    drawLine(border, Offset(w - 11 * u, y), Offset(w - 4 * u, y), u)
                }
            }
            else -> {
                drawLine(t.line, Offset.Zero, Offset(w, 0f), u)
                drawLine(t.accent, Offset.Zero, Offset(34 * u, 0f), 3 * u)
            }
        }
    }
}
