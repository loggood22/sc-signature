package com.minitools.scsignature

data class FoundPc(val name: String, val host: String, val port: Int, val pcId: String? = null)

/**
 * Last resolved NSD addresses. Android can emit a short-lived `onServiceLost` while the same mDNS
 * service is still present. Keep its last usable address for a grace period so the PC does not
 * disappear while the person types the pairing code, and so connection retries can still use it.
 */
internal class FoundPcList(
    private val clockMs: () -> Long = { System.nanoTime() / 1_000_000L },
    private val holdMs: Long = LOST_HOLD_MS,
) {
    private data class Entry(val pc: FoundPc, val lostAtMs: Long? = null)
    private val entries = linkedMapOf<String, Entry>()

    fun resolved(pc: FoundPc): List<FoundPc> {
        entries[pc.name] = Entry(pc)
        return snapshot()
    }

    fun lost(name: String): List<FoundPc> {
        entries[name]?.let { entries[name] = it.copy(lostAtMs = clockMs()) }
        return snapshot()
    }

    fun prune(): List<FoundPc> {
        val now = clockMs()
        entries.entries.removeAll { (_, entry) ->
            entry.lostAtMs?.let { now - it >= holdMs } == true
        }
        return snapshot()
    }

    fun clear() = entries.clear()

    fun nextExpiryDelayMs(): Long? {
        val now = clockMs()
        return entries.values.mapNotNull { it.lostAtMs?.let { lost -> (lost + holdMs - now).coerceAtLeast(0) } }
            .minOrNull()
    }

    private fun snapshot(): List<FoundPc> = entries.values.map { it.pc }.sortedBy { it.name }

    companion object {
        const val LOST_HOLD_MS = 30_000L
    }
}
