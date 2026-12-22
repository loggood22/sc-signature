package com.minitools.scsignature

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.security.cert.CertificateException

/** The app's pairing crypto against shared/pairing_vectors.json (made by the PC code, tools/make_pairing_vectors.py). */
class PairingTest {
    private val shared = File(System.getProperty("scsig.shared") ?: "../../shared")
    private val v = Wire.json.parseToJsonElement(File(shared, "pairing_vectors.json").readText()) as JsonObject

    @Test
    fun sameNumbersAsThePc() {
        for (c in v["cases"]!!.jsonArray) {
            val o = c.jsonObject
            fun s(k: String) = o[k]!!.jsonPrimitive.content
            val code = Pairing.normalize(s("typed"))
            assertEquals(s("code"), code)
            val key = Pairing.key(code!!, s("server_nonce"))
            assertEquals(s("key"), Pairing.hex(key))
            assertEquals(s("device_proof"), Pairing.proof("device", key, s("fp"), s("server_nonce"), s("device_nonce")))
            assertEquals(s("server_proof"), Pairing.proof("server", key, s("fp"), s("server_nonce"), s("device_nonce")))
        }
        for (bad in v["not_codes"]!!.jsonArray) assertNull(Pairing.normalize(bad.jsonPrimitive.content))
    }

    @Test
    fun trustRefusesWithoutPinOrPairing() {
        assertThrows(CertificateException::class.java) { PinnedTrust(null, false).checkServerTrusted(emptyArray(), "ECDHE") }
        assertThrows(CertificateException::class.java) { PinnedTrust("ab", true).checkClientTrusted(emptyArray(), "ECDHE") }
    }

    @Test
    fun loginMessagesAreWhatThePcExpects() {
        val login = Wire.json.parseToJsonElement(Outgoing.login("0123456789abcdef", "a".repeat(64))).jsonObject
        assertEquals("hello", login["type"]!!.jsonPrimitive.content)
        assertNull(login["pin"])
        val pair = Wire.json.parseToJsonElement(Outgoing.pair("f".repeat(32), "Pixel", "5".repeat(64))).jsonObject
        assertEquals(setOf("type", "nonce", "name", "proof", "v"), pair.keys)
        val ch = Wire.decode(File(shared, "protocol/challenge.json").readText())
        assertEquals("challenge", ch.type)
        assertEquals(4, ch.v)   // protocol 4 since 0.9.1 (docs/PROTOCOL.md "Version 4"); v2 devices do not gate on it
        assertTrue(ch.pairing == true)
        assertEquals(32, ch.nonce!!.length)
    }

    @Test
    fun vpnLanHintAppearsOnlyAfterRepeatedFailures() {
        assertFalse(shouldShowVpnLanHint(0))
        assertFalse(shouldShowVpnLanHint(1))
        assertTrue(shouldShowVpnLanHint(2))
    }
}
