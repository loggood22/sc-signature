package com.minitools.scsignature

import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.longClick
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class AutoChipTest {
    @get:Rule val compose = createComposeRule()

    @Test fun longPressDisablesUntilExplicitEnableAcrossRecreation() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val state = AppState(context)
        val saved = state.autoRouteEnabled
        try {
            state.updateAutoRouting(true)
            compose.setContent { AutoChip(state.autoRouteEnabled, state::updateAutoRouting) }
            compose.onNodeWithText(context.getString(R.string.auto_enabled)).performTouchInput { longClick() }
            compose.runOnIdle { assertFalse(AppState(context).autoRouteEnabled) }
            compose.onNodeWithText(context.getString(R.string.auto_disabled)).performClick()
            compose.runOnIdle { assertTrue(AppState(context).autoRouteEnabled) }
        } finally { state.updateAutoRouting(saved) }
    }
}
