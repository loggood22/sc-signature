package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class VisualStyleTest {
    @Test
    fun stylesAreDistinctAndUnknownFallsBackSafely() {
        assertEquals(5, VisualStyles.ids.distinct().size)
        assertEquals(VisualStyles.FLIGHT, VisualStyles.get("missing").id)
        assertTrue(VisualStyles.all.all { it.paddingH >= 16f && it.paddingV >= 12f })
        assertNotEquals(VisualStyles.get(VisualStyles.TACTICAL).cornerKind,
            VisualStyles.get(VisualStyles.GLASS).cornerKind)
    }

    @Test
    fun visualStyleDoesNotReplaceManufacturerIdentity() {
        val maker = ThemeSpec(id = "argo", accent = "#FF9F45")
        val flight = UiTheme(maker, null, VisualStyles.FLIGHT)
        val tactical = UiTheme(maker, null, VisualStyles.TACTICAL)
        assertEquals(flight.manufacturerAccent, tactical.manufacturerAccent)
        assertNotEquals(flight.hudBg, tactical.hudBg)
    }
}
