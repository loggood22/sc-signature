package com.minitools.scsignature

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.unit.dp
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class PowerGestureTest {
    @get:Rule val compose = createComposeRule()
    private var calls = 0
    private var installed by mutableStateOf(true)
    private val key get() = compose.onNodeWithContentDescription("Power")

    private fun show(enabled: Boolean = true) {
        compose.setContent {
            Column(Modifier.height(100.dp).verticalScroll(rememberScrollState())) {
                if (installed) HoldToConfirmPowerButton(enabled, "Power", true) { calls++ }
                Box(Modifier.height(300.dp))
            }
        }
    }

    @Test fun shortThenFullAndContinuedHold() {
        show()
        key.performTouchInput { down(center); advanceEventTime(499); up() }
        compose.runOnIdle { assertEquals(0, calls) }
        key.performTouchInput { down(center); advanceEventTime(500); up() }
        compose.runOnIdle { assertEquals(1, calls) }
        key.performTouchInput { down(center); advanceEventTime(1100); up() }
        compose.runOnIdle { assertEquals(2, calls) }
    }

    @Test fun leavingScrollingCancellingOrSecondFingerAborts() {
        show()
        key.performTouchInput { down(center); moveTo(Offset(-1f, center.y)); moveTo(center); advanceEventTime(600); up() }
        key.performTouchInput { down(center); cancel() }
        key.performTouchInput { down(0, center); down(1, center); advanceEventTime(600); up(1); up(0) }
        key.performTouchInput { down(center); moveTo(Offset(center.x, 0f)); advanceEventTime(600); up() }
        compose.runOnIdle { assertEquals(0, calls) }
    }

    @Test fun disposingPressedControlCancelsTimer() {
        show()
        key.performTouchInput { down(center) }
        compose.runOnUiThread { installed = false }
        compose.mainClock.advanceTimeBy(700)
        compose.runOnIdle { assertEquals(0, calls) }
    }

    @Test fun disabledNeverSends() {
        show(false)
        key.performTouchInput { down(center); advanceEventTime(600); up() }
        compose.runOnIdle { assertEquals(0, calls) }
    }
}
