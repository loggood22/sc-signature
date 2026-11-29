package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Test

class FoundPcListTest {
    @Test
    fun lostPcKeepsItsLastAddressForThirtySeconds() {
        var now = 1_000L
        val list = FoundPcList(clockMs = { now })
        val pc = FoundPc("Flight PC", "192.168.1.20", 8765, "abcd")

        assertEquals(listOf(pc), list.resolved(pc))
        assertEquals(listOf(pc), list.lost(pc.name))
        now += 29_999
        assertEquals(listOf(pc), list.prune())
        now += 1
        assertEquals(emptyList<FoundPc>(), list.prune())
    }

    @Test
    fun resolvingAgainCancelsThePendingRemovalAndRefreshesTheAddress() {
        var now = 1_000L
        val list = FoundPcList(clockMs = { now })
        val old = FoundPc("Flight PC", "192.168.1.20", 8765)
        val fresh = old.copy(host = "192.168.1.21")

        list.resolved(old)
        list.lost(old.name)
        now += 20_000
        assertEquals(listOf(fresh), list.resolved(fresh))
        now += 30_000
        assertEquals(listOf(fresh), list.prune())
    }
}
