package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CockpitActionTest {
    private val ids = listOf("v_lights", "v_toggle_landing_system")
    private fun catalogue(allowed: Boolean, bound: Boolean) = ControlsCatalogue(allowed,
        listOf(ControlGroup("Flight", ids.map { ControlButton(action = it, bound = bound) })), null)

    @Test fun eachTapSendsOneMatchingAction() {
        val sent = mutableListOf<String>()
        ids.forEach { cockpitAction(catalogue(true, true), it, sent::add)!!.invoke() }
        assertEquals(ids, sent)
    }

    @Test fun unavailableControlsHaveNoAction() {
        ids.forEach {
            assertNull(cockpitAction(catalogue(true, false), it) {})
            assertNull(cockpitAction(catalogue(false, true), it) {})
            assertNull(cockpitAction(null, it) {})
        }
    }
}
