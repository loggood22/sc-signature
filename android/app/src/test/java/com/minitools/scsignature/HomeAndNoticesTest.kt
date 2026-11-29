package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 0.5.2: the home screen's pair button, and only actionable refusals after a button press (owner 25.11). */
class HomeAndNoticesTest {
    @Test
    fun pairButtonIsOnTheHomeScreenOnlyWithoutALink() {
        assertTrue(showPairButton(Phase.Searching, pairingPending = false))           // paired, PC not found yet
        assertTrue(showPairButton(Phase.NeedsPairing("not paired"), pairingPending = false))
        assertTrue(showPairButton(Phase.Failed("lost"), pairingPending = false))
        assertTrue(showPairButton(Phase.Idle, pairingPending = false))
        assertFalse(showPairButton(Phase.Connected("PC"), pairingPending = false))    // linked: the button goes
        assertFalse(showPairButton(Phase.Demo, pairingPending = false))
        assertFalse(showPairButton(Phase.Searching, pairingPending = true))           // a press is running already
    }

    @Test
    fun aPressedButtonSaysNothingUnlessThePersonCanFixSomething() {
        assertNull(commandNotice(true, "pressed V"))                                   // no "sent"
        assertNull(commandNotice(false, "too fast: dropped (one command per 150 ms)"))
        assertNull(commandNotice(false, "busy: previous press still running (dropped)"))
        assertNull(commandNotice(false, "not an allowed action"))
        assertEquals(CommandNotice.CONTROL_OFF, commandNotice(false, "control from iPad is off on the PC"))
        assertEquals(CommandNotice.GAME_NOT_IN_FRONT, commandNotice(false, "Star Citizen is not the active window"))
        assertEquals(CommandNotice.NO_KEY, commandNotice(false, "no key bound"))
        assertEquals(CommandNotice.MOUSE_BINDING, commandNotice(false, "bound to the mouse in your profile: not pressed"))
        assertEquals(CommandNotice.UNSUPPORTED, commandNotice(false, "binding not supported (Ctrl+Alt+F9)"))
        assertEquals(CommandNotice.WRONG_MODE, commandNotice(false,
            "the game screen does not show the expected flight controls"))
    }

    @Test
    fun trademarkNoticeIsNeverBelowTenPoint() {
        assertTrue(LEGAL_NOTICE_SP.isSp && LEGAL_NOTICE_SP.value >= 10f)       // Fankit Guidelines 2b
    }
}
