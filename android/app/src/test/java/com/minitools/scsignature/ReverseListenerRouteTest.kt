package com.minitools.scsignature

import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ReverseListenerRouteTest {
    @Test
    fun physicalWifiWinsOverPrivateVpnAddress() {
        val selected = preferredPhysicalLanAddress(listOf(
            "tun0" to "10.44.0.2",
            "wlan0" to "192.168.50.23",
            "dummy0" to "10.0.0.1",
        ))
        assertEquals("wlan0" to "192.168.50.23", selected)
    }

    @Test
    fun virtualInterfacesAreRecognizedWithoutRejectingEthernet() {
        assertTrue(isVirtualLanInterface("tun0"))
        assertTrue(isVirtualLanInterface("Tailscale0"))
        assertFalse(isVirtualLanInterface("wlan0"))
        assertFalse(isVirtualLanInterface("eth0"))
    }

    @Test
    fun directDiscoveryReplyEchoesOnlyAValidNonceAndTlsIdentity() {
        val nonce = "ab".repeat(16)
        val reply = directDiscoveryReply(
            "SCSIG_DISCOVER_V1 $nonce", "Xiaomi", 49123, "12".repeat(8),
        )
        val json = Wire.json.parseToJsonElement(requireNotNull(reply)).jsonObject
        assertEquals("scsig_device_v1", json.getValue("type").jsonPrimitive.content)
        assertEquals(nonce, json.getValue("nonce").jsonPrimitive.content)
        assertEquals("49123", json.getValue("port").jsonPrimitive.content)
        assertEquals("12".repeat(8), json.getValue("id").jsonPrimitive.content)
        assertEquals(null, directDiscoveryReply("wrong", "Xiaomi", 49123, "12".repeat(8)))
        assertEquals(null, directDiscoveryReply("SCSIG_DISCOVER_V1 $nonce", "Xiaomi", 0, "12".repeat(8)))
    }
}
