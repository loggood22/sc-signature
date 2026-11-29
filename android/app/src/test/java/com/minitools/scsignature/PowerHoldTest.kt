package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PowerHoldTest {
    @Test fun fullHoldFiresOnceAtHalfASecond() {
        val hold = PowerHold(1000)
        assertEquals(.5f, hold.fraction(1250), .001f)
        assertFalse(hold.confirm(1499))
        assertTrue(hold.confirm(1500))
        assertFalse(hold.confirm(2000))
    }

    @Test fun cancelledShortHoldNeverFiresEvenIfFingerReturns() {
        val hold = PowerHold(1000)
        assertFalse(hold.confirm(1300))
        hold.cancel()
        assertFalse(hold.confirm(1500))
        assertFalse(hold.confirm(1900))
    }
}
