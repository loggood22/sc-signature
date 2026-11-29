package com.minitools.scsignature

import android.os.SystemClock
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.focusable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.disabled
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer

internal class PowerHold(private val startedAt: Long) {
    private var active = true
    fun fraction(now: Long) = ((now - startedAt) / 500f).coerceIn(0f, 1f)
    fun confirm(now: Long): Boolean {
        if (!active || fraction(now) < 1f) return false
        active = false
        return true
    }
    fun cancel() { active = false }
}

@Composable
internal fun HoldToConfirmPowerButton(enabled: Boolean, description: String, powered: Boolean,
                                     modifier: Modifier = Modifier.size(48.dp), label: String? = null,
                                     onConfirm: () -> Unit) {
    val t = LocalTheme.current
    val measurer = rememberTextMeasurer()
    val legend = label?.let { measurer.measure(it, TextStyle(fontFamily = t.family, fontWeight = FontWeight.SemiBold,
        fontSize = 14.sp, color = t.text)) }
    val send by rememberUpdatedState(onConfirm)
    var hold by remember(enabled) { mutableStateOf<PowerHold?>(null) }
    var progress by remember { mutableFloatStateOf(0f) }
    var touchPoint by remember { mutableStateOf<Offset?>(null) }
    fun start(point: Offset?, time: Long) {
        if (hold != null) return
        touchPoint = point
        progress = 0f
        hold = PowerHold(time)
    }
    fun stop() {
        hold?.cancel()
        hold = null
    }
    LaunchedEffect(hold) {
        val gesture = hold ?: return@LaunchedEffect
        while (true) {
            withFrameNanos { }
            val now = SystemClock.uptimeMillis()
            progress = gesture.fraction(now)
            if (gesture.confirm(now)) { send(); break }
        }
    }
    Canvas(modifier.background(if (powered) t.accent.copy(alpha = .21f) else t.hudPanelRaised)
        .semantics {
            role = Role.Button
            contentDescription = description
            if (!enabled) disabled()
            else onLongClick(label = description) {
                if (hold != null) false else { send(); true }
            }
        }
        .onFocusChanged { if (!it.isFocused && touchPoint == null) stop() }
        .onKeyEvent { event ->
            if (!enabled || event.key !in listOf(Key.Enter, Key.DirectionCenter, Key.Spacebar)) return@onKeyEvent false
            if (event.type == KeyEventType.KeyDown) start(null, SystemClock.uptimeMillis())
            else if (event.type == KeyEventType.KeyUp && touchPoint == null) {
                if (hold?.confirm(SystemClock.uptimeMillis()) == true) send()
                stop()
            }
            true
        }.focusable(enabled)
        .pointerInput(enabled) {
            if (!enabled) return@pointerInput
            try {
                awaitEachGesture {
                    val down = awaitFirstDown()
                    fun inside(point: Offset) = point.x >= 0 && point.x < size.width &&
                        point.y >= 0 && point.y < size.height
                    if (hold != null || !inside(down.position)) return@awaitEachGesture
                    down.consume()
                    start(down.position, down.uptimeMillis)
                    while (true) {
                        val event = awaitPointerEvent()
                        val touch = event.changes.singleOrNull() ?: break
                        if (touch.id != down.id || touch.isConsumed || !inside(touch.position)) break
                        if (!touch.pressed) {
                            if (hold?.confirm(touch.uptimeMillis) == true) send()
                            touch.consume()
                            break
                        }
                        if (awaitPointerEvent(PointerEventPass.Final).changes.any { it.isConsumed }) break
                    }
                    stop()
                }
            } finally { stop() }
        }) {
        val ink = if (enabled && powered) t.accent else if (enabled) t.text else t.dim
        val pen = Stroke(1.7.dp.toPx(), cap = StrokeCap.Round)
        val r = 8.dp.toPx()
        val mid = if (legend == null) this.center else Offset(21.dp.toPx(), this.center.y)
        if (hold != null) {
            val ring = size.minDimension * .46f
            val point = touchPoint ?: mid
            val dial = Offset(point.x.coerceIn(ring, size.width - ring), point.y.coerceIn(ring, size.height - ring))
            drawCircle(t.bg, ring, dial)
            drawArc(t.accent, -90f, 360f * progress, true, dial - Offset(ring, ring), Size(2 * ring, 2 * ring))
        }
        drawControlOutline(t, enabled, radius = 0.dp)
        val glyphInk = if (hold != null) t.text else ink
        val halo = pen.width + 2.dp.toPx()
        drawArc(t.bg, -58f, 296f, false, mid - Offset(r, r), Size(2 * r, 2 * r), style = Stroke(halo, cap = StrokeCap.Round))
        drawLine(t.bg, mid - Offset(0f, 10.dp.toPx()), mid - Offset(0f, 1.dp.toPx()), halo, StrokeCap.Round)
        drawArc(glyphInk, -58f, 296f, false, mid - Offset(r, r), Size(2 * r, 2 * r), style = pen)
        drawLine(glyphInk, mid - Offset(0f, 10.dp.toPx()), mid - Offset(0f, 1.dp.toPx()), pen.width, StrokeCap.Round)
        legend?.let { drawText(it, topLeft = Offset(44.dp.toPx(), mid.y - it.size.height / 2f)) }
    }
}
