package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class DemoTourGeneratorTest {
    @Test
    fun sameSeedProducesIdenticalFrames() {
        val a = DemoTourGenerator(42)
        val b = DemoTourGenerator(42)
        val ticks = listOf(0, 7, 19, 24, 31, 45, 59, 60, 121, 239, 240)

        assertEquals(ticks.map(a::telemetry), ticks.map(b::telemetry))
        assertNotEquals(DemoTourGenerator(41).telemetry(31), a.telemetry(31))
    }

    @Test
    fun tourUsesFourShipsInOrderAndLoopsEveryTwentyFourSeconds() {
        val generator = DemoTourGenerator()
        val expected = listOf("Gatac Hyūn", "Drake Cutlass Black", "Anvil Arrow", "MISC Prospector")

        assertEquals(expected, (0..3).map { generator.telemetry(it * 60).vehicle?.displayName })
        assertEquals(expected.first(), generator.telemetry(240).vehicle?.displayName)
    }

    @Test
    fun speedAcceleratesCruisesAndBrakesWithinPlausibleBounds() {
        val generator = DemoTourGenerator()
        repeat(4) { ship ->
            val start = ship * DemoTourGenerator.TICKS_PER_SHIP
            fun speed(tick: Int) = generator.telemetry(start + tick).vehicle?.flight?.instruments?.speed!!
            assertTrue("ship $ship must accelerate", speed(0) < speed(19))
            assertTrue("ship $ship must brake", speed(59) < speed(30))
        }

        repeat(240) { tick ->
            val telemetry = generator.telemetry(tick)
            val vehicle = telemetry.vehicle!!
            val instruments = vehicle.flight!!.instruments!!
            assertTrue(instruments.speed!! in 0.0..1_250.0)
            assertTrue(instruments.hydrogenFuel!! in 0.0..1.0)
            assertTrue(instruments.quantumFuel!! in 0.0..1.0)
            assertTrue(instruments.boost!!.reserves!! in 0.0..1.0)
            assertTrue(vehicle.shieldSectors!!.values.all { it in .35..1.0 })
            assertTrue(telemetry.frames!!.actor!!.vitals!!.health!!.fraction!! in 0.0..1.0)
        }
    }

    @Test
    fun shieldHitDropsAndRecoversWithoutMissingFrames() {
        val generator = DemoTourGenerator(77)
        repeat(4) { ship ->
            val start = ship * DemoTourGenerator.TICKS_PER_SHIP
            val before = generator.telemetry(start + 17).vehicle!!.shieldSectors!!.values.min()
            val hit = generator.telemetry(start + 24).vehicle!!.shieldSectors!!.values.min()
            val recovered = generator.telemetry(start + 59).vehicle!!.shieldSectors!!.values.min()
            assertTrue(hit < before - .35)
            assertTrue(recovered > hit + .35)
        }
        repeat(240) { tick ->
            val vehicle = generator.telemetry(tick).vehicle
            assertTrue(!vehicle?.displayName.isNullOrBlank())
            assertEquals(4, vehicle?.shieldSectors?.size)
        }
    }

    @Test
    fun scannerShotShowsOneClearDecodeAndOneHonestAlternative() {
        val clear = DemoFeed.shotScans[0]
        val choice = DemoFeed.shotScans[1]

        assertEquals("Gold", clear.candidates.single().name)
        assertEquals(3, clear.candidates.single().count)
        assertEquals(2, choice.candidates.size)
        assertEquals(choice.value, choice.candidates[0].expected)
        assertEquals(choice.value, choice.candidates[1].expected)
    }
}
