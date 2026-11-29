package com.minitools.scsignature

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The login on one link (LinkLogin) against a scripted PC, and the decisions about the path
 * (device -> PC first, PC -> device after a few seconds). Owner 25.11: "Connection established" only when it is
 * so — LoggedIn exists only after the PC's own hello on an authenticated link; in no other scenario.
 */
class LinkLoginTest {
    private val pcFp = "ab".repeat(32)
    private val listener = "cd".repeat(32)
    private val serverNonce = "11".repeat(16)
    private val deviceNonce = "22".repeat(16)
    private val code = "K7QM4XRT"

    private fun msg(vararg pairs: Pair<String, Any?>): String = Wire.json.encodeToString(JsonObject.serializer(), JsonObject(
        pairs.filter { it.second != null }.associate { (k, v) ->
            k to when (v) { is Boolean -> JsonPrimitive(v); is Number -> JsonPrimitive(v); else -> JsonPrimitive(v.toString()) }
        }))

    private fun challenge(pairing: Boolean = true) = msg("type" to "challenge", "v" to 2, "nonce" to serverNonce, "pairing" to pairing)
    private fun hello() = msg("type" to "hello", "server" to "GAMING-PC", "v" to 2, "device" to "0123456789abcdef")

    private fun login(pin: PairedPc? = null, typed: String? = code, fp: String? = pcFp) =
        LinkLogin(pin, typed, "Pixel 9", listener, { fp }, { deviceNonce })

    private fun pairedReply(proofCode: String = code) = msg(
        "type" to "paired", "device" to "0123456789abcdef", "token" to "e".repeat(64), "server" to "GAMING-PC",
        "proof" to Pairing.proof("server", Pairing.key(proofCode, serverNonce), pcFp, serverNonce, deviceNonce))

    @Test
    fun codePairingIsConnectedOnlyAfterThePcsHello() {
        val l = login()
        val sent = l.step(challenge()) as LoginStep.Send
        val pair = Wire.json.parseToJsonElement(sent.text).jsonObject
        assertEquals("pair", pair.getValue("type").jsonPrimitive.content)
        assertEquals(Pairing.proof("device", Pairing.key(code, serverNonce), pcFp, serverNonce, deviceNonce),
            pair.getValue("proof").jsonPrimitive.content)
        assertEquals(listener, pair.getValue("listener").jsonPrimitive.content)
        // data before the login is never believed
        assertEquals(LoginStep.Ignore, l.step(msg("type" to "scan")))
        assertEquals(LoginStep.Ignore, l.step(hello()))                       // a hello before "paired": ignored
        val paired = l.step(pairedReply()) as LoginStep.Paired
        assertEquals(pcFp, paired.fp)
        assertFalse(l.loggedIn)                                                // credentials alone are not "connected"
        assertTrue(l.step(hello()) is LoginStep.LoggedIn)
        assertTrue(l.loggedIn)
        assertTrue(l.step(msg("type" to "scan")) is LoginStep.Data)
    }

    @Test
    fun noFalseConnectedForAWrongCodeAnExpiredCodeAClosedWindowOrAPcThatCannotProveTheCode() {
        for (error in listOf("bad_code", "code_expired", "pairing_closed")) {
            val l = login()
            assertTrue(l.step(challenge()) is LoginStep.Send)
            val refused = l.step(msg("type" to "error", "error" to error)) as LoginStep.Refused
            assertEquals(error, refused.error)
            assertEquals(LoginStep.Ignore, l.step(hello()))
            assertFalse(l.loggedIn)
        }
        // a PC that does not know the code (a relay, another PC) cannot make the "paired" proof
        val l = login()
        l.step(challenge())
        val abort = l.step(pairedReply(proofCode = "00000000")) as LoginStep.Abort
        assertTrue(abort.badProof)
        assertEquals(LoginStep.Ignore, l.step(hello()))
        assertFalse(l.loggedIn)
    }

    @Test
    fun withoutACodeOrAPairingNothingIsSentInEitherDirection() {
        val l = login(pin = null, typed = null)
        assertTrue(l.step(challenge()) is LoginStep.Abort)
        assertFalse(l.loggedIn)
        // a typed code but no window open on that PC: refused locally, not one of the PC's tries spent
        assertEquals(LoginStep.Refused("pairing_closed", pcFp), login().step(challenge(pairing = false)))
        // the PC -> device listener admits nobody without a code or a saved pairing of exactly that certificate
        assertEquals(Admission.Reject, reverseAdmission(pcFp, emptyList(), null, null, linkUp = false))
        val other = PairedPc("ef".repeat(32), "Other PC", "0123456789abcdef", "a".repeat(64))
        assertEquals(Admission.Reject, reverseAdmission(pcFp, listOf(other), null, null, linkUp = false))
    }

    @Test
    fun savedPairingLogsInWithItsTokenAndTheListenerOnly() {
        val pin = PairedPc(pcFp, "GAMING-PC", "0123456789abcdef", "a".repeat(64))
        val l = login(pin = pin, typed = null)
        val sent = Wire.json.parseToJsonElement((l.step(challenge(pairing = false)) as LoginStep.Send).text).jsonObject
        assertEquals("hello", sent.getValue("type").jsonPrimitive.content)
        assertEquals("a".repeat(64), sent.getValue("token").jsonPrimitive.content)
        assertEquals(listener, sent.getValue("listener").jsonPrimitive.content)
        assertTrue(l.step(hello()) is LoginStep.LoggedIn)
        // the token never goes to another certificate
        val elsewhere = login(pin = pin, typed = null, fp = "ef".repeat(32))
        assertTrue(elsewhere.step(challenge()) is LoginStep.Abort)
        assertEquals(Admission.Login(pin), reverseAdmission(pcFp, listOf(pin), null, null, linkUp = false))
    }

    @Test
    fun theTabletConnectsFirstThePcComesToTheTabletOnlyAfterAFewSeconds() {
        val t0 = 100_000L
        fun wanted(now: Long, linkUp: Boolean = false, hasPairing: Boolean = false, pending: Boolean = true) =
            listenerWanted(started = true, demo = false, linkUp = linkUp, hasPairing = hasPairing, pairingPending = pending,
                           tryingSinceMs = t0, nowMs = now)
        assertFalse(wanted(t0))                                  // step 1: tablet -> PC alone
        assertFalse(wanted(t0 + REVERSE_AFTER_MS - 1))
        assertTrue(wanted(t0 + REVERSE_AFTER_MS))                // step 2: no link yet -> the PC may come to the tablet
        assertFalse(wanted(t0 + REVERSE_AFTER_MS, linkUp = true)) // a link in either direction closes it
        assertFalse(wanted(t0 + 60_000, pending = false))        // nothing to log in with: never open
        assertTrue(wanted(t0 + 60_000, pending = false, hasPairing = true))  // a paired tablet reconnects by itself
        assertFalse(listenerWanted(true, demo = true, linkUp = false, hasPairing = true, pairingPending = true,
                                   tryingSinceMs = t0, nowMs = t0 + 60_000))
        assertTrue(REVERSE_AFTER_MS < PAIR_SEARCH_MS && PAIR_SEARCH_MS <= 20_000L)   // both ways inside one press
    }

    @Test
    fun timeoutNamesTheReasonAndRefusalsAreWords() {
        assertEquals(PairTimeout.PC_NOT_FOUND, pairTimeout(foundPcs = 0, typedAddress = false))
        assertEquals(PairTimeout.PC_NOT_ANSWERING, pairTimeout(foundPcs = 1, typedAddress = false))
        assertEquals(PairTimeout.PC_NOT_ANSWERING, pairTimeout(foundPcs = 0, typedAddress = true))
        assertEquals(Refusal.WRONG_CODE, refusal("bad_code"))
        assertEquals(Refusal.CODE_EXPIRED, refusal("code_expired"))
        assertEquals(Refusal.PAIRING_CLOSED, refusal("pairing_closed"))
        assertEquals(Refusal.OTHER, refusal("something new"))
    }

    @Test
    fun pairingWithAChosenPcAdmitsOnlyThatPc() {
        assertEquals(Admission.Pair(code), reverseAdmission(pcFp, emptyList(), code, pcFp.take(16), linkUp = false))
        assertEquals(Admission.Reject, reverseAdmission(pcFp, emptyList(), code, "ef".repeat(8), linkUp = false))
        assertEquals(Admission.Pair(code), reverseAdmission(pcFp, emptyList(), code, null, linkUp = false))
        assertEquals(Admission.Reject, reverseAdmission(pcFp, emptyList(), code, null, linkUp = true))
    }
}
