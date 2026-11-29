package com.minitools.scsignature

import org.junit.Assert.*
import org.junit.Test

class CockpitNavigationTest {
    @Test fun publicNavigationHasExactlyThreeTabs() {
        val nav = CockpitNavigation(context = "ship", ship = "DRAK_Cutlass_Black")
        assertEquals(listOf("ship", "scanner", "body"), TABS)
        assertTrue(TABS.all(nav::permits))
        assertFalse(nav.permits("removed-specialist-screen"))
    }

    @Test fun contextChoosesShipOrOnFootFallback() {
        assertEquals("ship", CockpitNavigation(context = "ship").fallback())
        assertEquals("body", CockpitNavigation(context = "eva").fallback())
    }

    @Test fun headingReflectsEachSampleThroughNorthOnTheSameFrame() {
        assertEquals(listOf("359.8°","359.9°","0.0°","0.1°","0.2°"),
            listOf(-.2,-.1,360.0,360.1,360.2).map(::compassLabel))
    }
}
