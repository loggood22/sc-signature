package com.minitools.scsignature

import org.junit.Assert.*
import org.junit.Test

class CockpitNavigationTest {
    @Test fun publicNavigationHasFiveTabs() {
        val nav = CockpitNavigation(context = "ship", ship = "DRAK_Cutlass_Black")
        assertEquals(listOf("ship", "scanner", "body", "blueprints", "ores"), TABS)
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

    @Test fun eachOperatorEdgeReleasesManualSelectionExactlyOnce() {
        var tab: String? = null
        var previous: String? = null
        for (op in listOf("FLIGHT", "SCANNING", "MINING", "SALVAGE", "TURRET", "MISSILE",
                          "QUANTUM_NAVIGATION", "REFUEL", "COMBAT", "FLIGHT")) {
            val next = if (op == "SCANNING") "scanner" else "ship"
            val event = Envelope(type = "mode", tab = next, operatorMode = op, routeEdge = true)
            assertTrue(freshRouteEdge(tab, event, tab == null, previous))
            assertEquals(next, routeOnModeEdge(next, tab, true))
            assertEquals(if (op == "TURRET" || op == "MISSILE") "weapons" else "overview", shipPageFor(op))
            assertFalse(freshRouteEdge(next, event, false, op))
            assertFalse(freshRouteEdge(null, event.copy(routeEdge = false), true))
            tab = next
            previous = op
        }
        assertNull(routeOnModeEdge("scanner", "ship", false))
        assertEquals("body", routeOnModeEdge("body", "ship", false))
    }

    @Test fun liveReadoutsAreOptional() {
        val demo = DemoTourGenerator()
        val foot = demo.stillTelemetry("foot")
        assertNull(foot.frames?.actor?.state?.trackedContract)
        assertEquals("New Babbage", foot.frames?.actor?.state?.location?.hierarchy?.last()?.displayName)
        assertNull(foot.frames?.game?.debug)
        assertEquals("MENU", demo.stillTelemetry("menu").frames?.game?.phase)
        assertEquals("unauthenticated", demo.stillTelemetry("auth").status)
        assertEquals("SPOOLING", QuantumTravel("IDLE", .4).phase)
        assertEquals("ALIGNING", QuantumTravel("ALIGNING", .4).phase)
        assertEquals("0:00", timeLeft(1000, 1001))
        assertEquals("1:01:01", timeLeft(3661000, 0))
        assertNull(GameFrame().phase)
        for (reason in listOf("RATE_LIMITED", "FILTERED", "MAP_INACTIVE", "HOLD_NOT_ALLOWED",
                              "UNKNOWN_ACTION", "FAILED", "UNAUTHENTICATED")) {
            assertEquals(reason, commandNotice(false, reason)?.name)
            assertNull(commandNotice(true, reason))
        }
    }
}
