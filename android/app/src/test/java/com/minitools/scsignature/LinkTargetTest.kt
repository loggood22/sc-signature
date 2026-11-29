package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.TimeUnit

class LinkTargetTest {
    private val fpA = "aa".repeat(32)
    private val fpB = "bb".repeat(32)
    private fun paired(fp: String, address: String? = null) = PairedPc(fp, "PC-$fp".take(5), "d".repeat(16), "t".repeat(64), address)
    private val pcA = FoundPc("A", "192.168.1.10", 8765, fpA.take(16))
    private val pcB = FoundPc("B", "192.168.1.11", 8765, fpB.take(16))
    private val stranger = FoundPc("X", "192.168.1.12", 8765, "cc".repeat(8))

    @Test fun anUnpairedPcSeenFirstNeverBlocksThePairedOne() {
        // the paired PC is not visible yet: keep searching, do not ask for a code (owner: "no pairings at all" only)
        assertEquals(NextLink.Search, nextLink(listOf(stranger), listOf(paired(fpA)), null, false, null, 0))
        assertEquals(NextLink.Connect(pcA), nextLink(listOf(stranger, pcA), listOf(paired(fpA)), null, false, null, 0))
    }

    @Test fun aCodeIsAskedForOnlyWhenNothingIsPaired() {
        assertEquals(NextLink.NeedsCode, nextLink(listOf(stranger), emptyList(), null, false, null, 0))
        assertEquals(NextLink.Search, nextLink(emptyList(), emptyList(), null, false, null, 0))
    }

    @Test fun theLastUsedPcIsPreferred() {
        val both = listOf(paired(fpA), paired(fpB))
        assertEquals(NextLink.Connect(pcB), nextLink(listOf(pcA, pcB), both, fpB, false, null, 0))
        assertEquals(NextLink.Connect(pcA), nextLink(listOf(pcA, pcB), both, null, false, null, 0))
    }

    @Test fun savedAddressesAreTriedInTurnWithoutDiscovery() {
        val both = listOf(paired(fpA, "192.168.1.10:8765"), paired(fpB, "10.0.0.5:9000"))
        val first = nextLink(emptyList(), both, fpB, false, null, 0) as NextLink.Connect
        val second = nextLink(emptyList(), both, fpB, false, null, 1) as NextLink.Connect
        assertEquals("10.0.0.5" to 9000, first.pc.host to first.pc.port)
        assertEquals("192.168.1.10", second.pc.host)
    }

    @Test fun pairingUsesTheChosenTargetElseTheOnlyPcElseAsks() {
        val typed = FoundPc("192.168.1.30:8765", "192.168.1.30", 8765)
        assertEquals(NextLink.Connect(typed), nextLink(listOf(pcA, pcB), emptyList(), null, true, typed, 0))
        assertEquals(NextLink.Connect(pcA), nextLink(listOf(pcA), emptyList(), null, true, null, 0))
        assertEquals(NextLink.ChoosePc, nextLink(listOf(pcA, pcB), emptyList(), null, true, null, 0))
        assertEquals(NextLink.Search, nextLink(emptyList(), emptyList(), null, true, null, 0))
    }

    @Test fun aPcWithoutIdIsMatchedByItsSavedAddressOnlyNeverByGuessing() {
        val noId = FoundPc("Old", "192.168.1.40", 8765, null)
        assertNull(pairingFor(noId, listOf(paired(fpA))))                       // the only pairing is not "probably it"
        assertEquals(fpA, pairingFor(noId, listOf(paired(fpA, "192.168.1.40:8765")))?.fp)
        assertNull(pairingFor(stranger, listOf(paired(fpA))))
    }

    @Test fun addressesParseWithTheDefaultPort() {
        assertEquals("192.168.1.20" to 8765, LanAddress.parse(" 192.168.1.20 "))
        assertEquals("192.168.1.20" to 9001, LanAddress.parse("192.168.1.20:9001"))
        assertEquals("gaming-pc.local" to 8765, LanAddress.parse("gaming-pc.local"))
        assertEquals("fe80::1" to 8765, LanAddress.parse("fe80::1"))
        assertEquals("fe80::1" to 8000, LanAddress.parse("[fe80::1]:8000"))
        assertNull(LanAddress.parse(""))
        assertNull(LanAddress.parse("192.168.1.20:0"))
        assertNull(LanAddress.parse("192.168.1.20:http"))
        assertNull(LanAddress.parse("http://192.168.1.20"))
        assertEquals("[fe80::1]:8765", LanAddress.format("fe80::1", 8765))
        assertEquals("192.168.1.20:8765", LanAddress.format("192.168.1.20", 8765))
    }

    @Test fun onlyLocalNetworkAddressesAreAccepted() {
        for (ok in listOf("192.168.1.20", "10.1.2.3", "172.16.0.9", "169.254.3.4", "fe80::1", "fd12::3", "gaming-pc.local", "gamingpc"))
            assertTrue(ok, LanAddress.isLocal(ok))
        for (no in listOf("8.8.8.8", "172.32.0.1", "127.0.0.1", "2001:db8::1", "example.com", "999.1.1.1"))
            assertFalse(no, LanAddress.isLocal(no))
    }

    @Test fun mobileDataAndTemporaryIpv6DoNotCountAsANetworkChange() {
        val wifi = NetEntry(true, false, false, "wlan0", listOf(ip("192.168.1.5"), ip("fe80::1"), ip("2001:db8::1234")))
        val cell = NetEntry(false, false, false, "rmnet0", listOf(ip("10.64.0.2")))
        val base = lanSignature(listOf(wifi, cell))
        assertEquals(base, lanSignature(listOf(wifi.copy(addresses = wifi.addresses.dropLast(1) + ip("2001:db8::9999")), cell)))
        assertEquals(base, lanSignature(listOf(wifi, cell.copy(addresses = listOf(ip("10.64.9.9"))))))
        assertEquals(base, lanSignature(listOf(wifi)))
        assertTrue(base != lanSignature(listOf(wifi.copy(addresses = listOf(ip("192.168.1.6"))))))
        assertTrue(base != lanSignature(listOf(wifi, NetEntry(false, false, true, "tun0", listOf(ip("10.8.0.2"))))))
    }

    @Test fun theOpenLinkSurvivesWhenItsOwnAddressRemains() {
        val wifi = NetEntry(true, false, false, "wlan0", listOf(ip("192.168.1.5")))
        val vpn = NetEntry(false, false, true, "tun0", listOf(ip("10.8.0.2")))
        assertTrue(linkAddressStillPresent(ip("192.168.1.5"), listOf(wifi, vpn)))
        assertFalse(linkAddressStillPresent(ip("192.168.1.5"), listOf(vpn)))
        assertFalse(linkAddressStillPresent(ip("10.8.0.2"), listOf(wifi, vpn)))   // a link through the tunnel is rebuilt
        assertFalse(linkAddressStillPresent(null, listOf(wifi)))
    }

    @Test fun theWebSocketPathUsesTheRecordingSocketFactory() {
        // OkHttp's WebSocket drops EventListeners; the link's own address must still be readable
        ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { server ->
            server.soTimeout = 5_000
            val sockets = RecordingSocketFactory()
            val ws = okhttp3.OkHttpClient.Builder().socketFactory(sockets).connectTimeout(5, TimeUnit.SECONDS).build()
                .newWebSocket(okhttp3.Request.Builder().url("ws://127.0.0.1:${server.localPort}/ws").build(),
                              object : okhttp3.WebSocketListener() {})
            server.accept().use { peer ->
                // The server may accept before OkHttp's thread returns from connect(); until then the client
                // socket still reports 0.0.0.0. Wait (bounded) for the client side to be connected, then compare.
                val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5)
                while (sockets.last?.isConnected != true && System.nanoTime() < deadline) Thread.sleep(5)
                assertEquals(peer.inetAddress, sockets.last?.localAddress)
                assertEquals(ip("127.0.0.1"), sockets.last?.localAddress)
            }
            ws.cancel()
        }
    }

    private fun ip(s: String): InetAddress = InetAddress.getByName(s)
}
