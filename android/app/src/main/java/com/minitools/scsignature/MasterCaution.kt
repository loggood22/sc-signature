package com.minitools.scsignature

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.keyframes
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Last child of App's root box: full-window, including system insets, with no pointer-input modifier. */
@Composable
fun MasterCautionOverlay(
    annunciators: Map<String, String>?,
    enabled: Boolean,
    blinkingEnabled: Boolean,
) {
    val p = if (enabled) MasterCautionModel.presentation(annunciators) else null
    if (p == null) return

    val transition = rememberInfiniteTransition(label = "master-caution")
    val shield = "shld" in p.annunciators
    val pulse = blinkingEnabled && (p.flashes || shield)
    val dimAlpha = if (!pulse) 1f else when (p.level) {
        CautionLevel.Weak -> 0.52f
        CautionLevel.Medium -> 0.30f
        CautionLevel.Strong -> 0.12f
    }
    val shieldHalfCycleMs = when (p.level) {
        CautionLevel.Weak -> 714
        CautionLevel.Medium -> 385
        CautionLevel.Strong -> 208
    }
    val flashAlpha by transition.animateFloat(
        initialValue = 1f,
        targetValue = dimAlpha,
        animationSpec = if (shield) {
            infiniteRepeatable(
                animation = tween(shieldHalfCycleMs, easing = FastOutSlowInEasing),
                repeatMode = RepeatMode.Reverse,
            )
        } else {
            // Hard 3 Hz flash for immediate missile/proximity/impact alerts.
            infiniteRepeatable(
                animation = keyframes {
                    durationMillis = 333
                    1f at 0
                    1f at 166
                    dimAlpha at 167
                    dimAlpha at 332
                },
                repeatMode = RepeatMode.Restart,
            )
        },
        label = "master-caution-3hz",
    )
    val color = Color(android.graphics.Color.parseColor(p.mainColor))
    val stripeColor = Color(android.graphics.Color.parseColor("#111820"))
    val plaqueColor = Color(android.graphics.Color.parseColor("#111820"))
    // Canvas coordinates are physical display pixels. Keep the perimeter deliberately quiet:
    // weak 2 px, medium 3 px, strong 4 px on every screen density.
    val thicknessPx = p.lineWidthPx

    BoxWithConstraints(Modifier.fillMaxSize().alpha(flashAlpha)) {
        Canvas(Modifier.fillMaxSize()) {
            val w = thicknessPx.coerceAtLeast(1f)
            if (shield) {
                val reach = when (p.level) {
                    CautionLevel.Weak -> 28.dp.toPx()
                    CautionLevel.Medium -> 48.dp.toPx()
                    CautionLevel.Strong -> 72.dp.toPx()
                }
                val glow = color.copy(alpha = when (p.level) {
                    CautionLevel.Weak -> 0.24f
                    CautionLevel.Medium -> 0.38f
                    CautionLevel.Strong -> 0.58f
                })
                drawRect(Brush.verticalGradient(listOf(glow, Color.Transparent), 0f, reach),
                    size = androidx.compose.ui.geometry.Size(size.width, reach))
                drawRect(Brush.verticalGradient(listOf(Color.Transparent, glow), size.height - reach, size.height),
                    topLeft = Offset(0f, size.height - reach), size = androidx.compose.ui.geometry.Size(size.width, reach))
                drawRect(Brush.horizontalGradient(listOf(glow, Color.Transparent), 0f, reach),
                    size = androidx.compose.ui.geometry.Size(reach, size.height))
                drawRect(Brush.horizontalGradient(listOf(Color.Transparent, glow), size.width - reach, size.width),
                    topLeft = Offset(size.width - reach, 0f), size = androidx.compose.ui.geometry.Size(reach, size.height))
            }
            drawRect(color, size = androidx.compose.ui.geometry.Size(size.width, w))
            drawRect(color, topLeft = Offset(0f, size.height - w), size = androidx.compose.ui.geometry.Size(size.width, w))
            drawRect(color, size = androidx.compose.ui.geometry.Size(w, size.height))
            drawRect(color, topLeft = Offset(size.width - w, 0f), size = androidx.compose.ui.geometry.Size(w, size.height))

            if (p.striped) {
                val border = Path().apply {
                    fillType = PathFillType.EvenOdd
                    addRect(Rect(0f, 0f, size.width, size.height))
                    if (size.width > 2 * w && size.height > 2 * w) addRect(Rect(w, w, size.width - w, size.height - w))
                }
                clipPath(border) {
                    val spacing = maxOf(12f, w * 0.95f)
                    val stroke = maxOf(5f, w * 0.34f)
                    var x = -size.height
                    while (x < size.width + size.height) {
                        drawLine(stripeColor, Offset(x, size.height), Offset(x + size.height, 0f), stroke)
                        x += spacing
                    }
                }
            } else if (p.annunciator == "shld") {
                val rail = w + 6.dp.toPx()
                val stroke = maxOf(1f, w - 1f)
                listOf(0.08f to 0.28f, 0.38f to 0.62f, 0.72f to 0.92f).forEach { (lo, hi) ->
                    drawLine(color, Offset(size.width * lo, rail), Offset(size.width * hi, rail), stroke)
                    drawLine(color, Offset(size.width * lo, size.height - rail), Offset(size.width * hi, size.height - rail), stroke)
                    drawLine(color, Offset(rail, size.height * lo), Offset(rail, size.height * hi), stroke)
                    drawLine(color, Offset(size.width - rail, size.height * lo), Offset(size.width - rail, size.height * hi), stroke)
                }
            } else if (p.annunciator == "hit") {
                val reach = 10.dp.toPx()
                val stroke = maxOf(1f, w - 1f)
                listOf(0.08f, 0.50f, 0.92f).forEach { f ->
                    drawLine(color, Offset(size.width * f - reach, w), Offset(size.width * f, w + reach), stroke)
                    drawLine(color, Offset(size.width * f, size.height - w - reach), Offset(size.width * f + reach, size.height - w), stroke)
                    drawLine(color, Offset(w, size.height * f - reach), Offset(w + reach, size.height * f), stroke)
                    drawLine(color, Offset(size.width - w - reach, size.height * f), Offset(size.width - w, size.height * f + reach), stroke)
                }
            } else {
                val corner = maxOf(42f, w * 4f)
                val cornerStroke = maxOf(w + 2f, w * 1.65f)
                listOf(
                    Offset(0f, corner) to Offset(corner, 0f),
                    Offset(size.width - corner, 0f) to Offset(size.width, corner),
                    Offset(size.width, size.height - corner) to Offset(size.width - corner, size.height),
                    Offset(corner, size.height) to Offset(0f, size.height - corner),
                ).forEach { (start, end) ->
                    val path = Path().apply {
                        moveTo(start.x, start.y)
                        lineTo(if (start.x == 0f || start.x == size.width) start.x else end.x, if (start.y == 0f || start.y == size.height) start.y else end.y)
                        lineTo(end.x, end.y)
                    }
                    drawPath(path, color, style = Stroke(cornerStroke))
                }
            }
        }

        val context = LocalContext.current
        val plaqueText = p.annunciators.joinToString(" · ") { context.getString(labelResource(it)) }
        Box(
            Modifier.align(Alignment.TopCenter).widthIn(max = maxHeight * 0.58f)
                .background(plaqueColor).border(2.dp, color)
                .padding(horizontal = 18.dp, vertical = 9.dp),
            contentAlignment = Alignment.Center,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                ThreatIcon(p.annunciator, color)
                QText(
                    text = plaqueText,
                    size = p.labelSp.sp,
                    color = color,
                    weight = FontWeight.Black,
                    tracking = 2.2f,
                    maxLines = 1,
                )
            }
        }
    }
}

@Composable
private fun ThreatIcon(kind: String, color: Color) {
    Canvas(Modifier.size(30.dp)) {
        val s = size.minDimension
        val stroke = maxOf(2f, s * 0.08f)
        when (kind) {
            "shld" -> {
                val shield = Path().apply {
                    moveTo(s * 0.50f, s * 0.08f); lineTo(s * 0.86f, s * 0.23f)
                    lineTo(s * 0.80f, s * 0.66f); lineTo(s * 0.50f, s * 0.91f)
                    lineTo(s * 0.20f, s * 0.66f); lineTo(s * 0.14f, s * 0.23f); close()
                }
                // A check mark reads as "shields OK", which contradicts a warning. The solid silhouette
                // uses the exact perimeter-alert colour and stays unambiguous for colour-blind players.
                drawPath(shield, color)
            }
            "hit" -> {
                drawCircle(color, s * 0.23f, Offset(s * 0.50f, s * 0.50f), style = Stroke(stroke))
                drawLine(color, Offset(s * 0.50f, s * 0.05f), Offset(s * 0.50f, s * 0.26f), stroke)
                drawLine(color, Offset(s * 0.50f, s * 0.74f), Offset(s * 0.50f, s * 0.95f), stroke)
                drawLine(color, Offset(s * 0.05f, s * 0.50f), Offset(s * 0.26f, s * 0.50f), stroke)
                drawLine(color, Offset(s * 0.74f, s * 0.50f), Offset(s * 0.95f, s * 0.50f), stroke)
                drawCircle(color, stroke * 0.8f, Offset(s * 0.50f, s * 0.50f))
            }
            else -> {
                val tri = Path().apply {
                    moveTo(s * 0.50f, s * 0.10f); lineTo(s * 0.92f, s * 0.86f); lineTo(s * 0.08f, s * 0.86f); close()
                }
                drawPath(tri, color, style = Stroke(stroke))
                drawLine(color, Offset(s * 0.50f, s * 0.36f), Offset(s * 0.50f, s * 0.62f), stroke)
                drawCircle(color, radius = stroke * 0.7f, center = Offset(s * 0.50f, s * 0.74f))
            }
        }
    }
}

private fun labelResource(key: String): Int = when (key) {
    "prox" -> R.string.caution_proximity
    "misl" -> R.string.caution_missile
    "hit" -> R.string.caution_hit
    "shld" -> R.string.caution_shields
    "pwr" -> R.string.caution_power
    "wpn" -> R.string.caution_weapons
    "thr" -> R.string.caution_thrusters
    "cool" -> R.string.caution_cooling
    "qdrv" -> R.string.caution_quantum_drive
    else -> R.string.caution_radar
}
