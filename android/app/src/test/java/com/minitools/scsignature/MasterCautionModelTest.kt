package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MasterCautionModelTest {
    @Test fun nominalAndOffHaveNoFrame() {
        assertNull(MasterCautionModel.presentation(null))
        assertNull(MasterCautionModel.presentation(mapOf("prox" to "NOMINAL", "misl" to "OFF")))
        assertNull(MasterCautionModel.presentation(mapOf("shld" to "MINOR_ON")))
        assertNull(MasterCautionModel.presentation(mapOf("shld" to "MINOR_FLASHING")))
        assertEquals("shld", MasterCautionModel.presentation(mapOf("shld" to "MAJOR_ON"))?.annunciator)
    }

    @Test fun proximityIsSolidWithCornersAndFlashes() {
        val p = MasterCautionModel.presentation(mapOf("prox" to "MINOR_FLASHING"))!!
        assertEquals(CautionSeverity.Minor, p.severity)
        assertEquals("prox", p.annunciator)
        assertFalse(p.striped)
        assertTrue(p.flashes)
        assertEquals(CautionLevel.Weak, p.level)
        assertEquals(CautionPattern.SolidCorners, p.pattern)
        assertEquals(2f, p.lineWidthPx)
        assertEquals("#F2C14E", p.mainColor)
    }

    @Test fun missileIsFrequentZebraAndFlashes() {
        val p = MasterCautionModel.presentation(mapOf("misl" to "MAJOR_ON"))!!
        assertEquals(CautionSeverity.Major, p.severity)
        assertTrue(p.striped)
        assertFalse(p.flashes)
        assertEquals(CautionLevel.Medium, p.level)
        assertEquals(CautionPattern.Zebra, p.pattern)
        assertEquals(3f, p.lineWidthPx)
        assertEquals("#EA1F1A", p.mainColor)
        assertEquals(34f, p.labelSp)
    }

    @Test fun majorBeatsHigherPriorityMinor() {
        val p = MasterCautionModel.presentation(mapOf("prox" to "MINOR_ON", "misl" to "MAJOR_FLASHING"))!!
        assertEquals(CautionSeverity.Major, p.severity)
        assertEquals("misl", p.annunciator)
        assertEquals(CautionLevel.Strong, p.level)
        assertEquals(4f, p.lineWidthPx)
    }

    @Test fun labelPriorityIsProximityThenMissileAndIgnoresOthers() {
        val allMajor = mapOf("misl" to "MAJOR_ON", "prox" to "MAJOR_ON")
        assertEquals("prox", MasterCautionModel.presentation(allMajor)?.annunciator)
        assertEquals("misl", MasterCautionModel.presentation(mapOf("hit" to "MINOR_ON", "misl" to "MINOR_ON"))?.annunciator)
    }

    @Test fun strongerFlashingMajorBeatsSteadyMajorRegardlessOfThreatPriority() {
        val p = MasterCautionModel.presentation(mapOf("prox" to "MAJOR_ON", "misl" to "MAJOR_FLASHING"))!!
        assertEquals("misl", p.annunciator)
        assertEquals(CautionLevel.Strong, p.level)
        assertTrue(p.flashes)
    }

    @Test fun shieldAndHitAtTheSameLevelAreBothPreserved() {
        val p = MasterCautionModel.presentation(mapOf("shld" to "MAJOR_ON", "hit" to "MAJOR_ON"))!!
        assertEquals(listOf("shld", "hit"), p.annunciators)
        assertEquals(CautionLevel.Medium, p.level)
    }
}
