package com.minitools.scsignature

import java.net.Inet4Address
import java.net.Inet6Address
import java.net.InetAddress
import java.net.Socket
import javax.net.SocketFactory

/**
 * Pure link decisions (unit-tested): which PC to open next, which saved pairing a discovered PC belongs to,
 * what a typed address means and which network changes matter. AppState only carries them out.
 */

/** The saved pairing of a discovered or typed PC: by the id in its announcement, else by its saved address. */
internal fun pairingFor(pc: FoundPc, paired: List<PairedPc>): PairedPc? {
    val id = pc.pcId
    if (!id.isNullOrEmpty()) paired.firstOrNull { it.fp.startsWith(id) }?.let { return it }
    val address = LanAddress.format(pc.host, pc.port)
    return paired.firstOrNull { it.address == address }
}

internal sealed interface NextLink {
    /** open this PC: with the typed code (pairing) or with its saved token (login) */
    data class Connect(val pc: FoundPc) : NextLink
    /** nothing to open yet: keep looking */
    data object Search : NextLink
    /** PCs are visible but this device is paired with none of them and no code was typed */
    data object NeedsCode : NextLink
    /** a code was typed without choosing, and several PCs answer */
    data object ChoosePc : NextLink
}

/**
 * One choice for every caller (discovery, the supervisor, Pair):
 *  - while pairing: the chosen PC or typed address, else the only PC found;
 *  - otherwise: a paired PC that discovery sees (the last used first), else a paired PC's saved address
 *    (in turn, so several saved PCs are all tried), else "needs a code" only when nothing is paired at all.
 */
internal fun nextLink(
    found: List<FoundPc>,
    paired: List<PairedPc>,
    lastFp: String?,
    pairing: Boolean,
    pairingTarget: FoundPc?,
    turn: Int,
): NextLink {
    if (pairing) return when {
        pairingTarget != null -> NextLink.Connect(pairingTarget)
        found.size == 1 -> NextLink.Connect(found.single())
        found.size > 1 -> NextLink.ChoosePc
        else -> NextLink.Search
    }
    val seen = found.mapNotNull { pc -> pairingFor(pc, paired)?.let { pc to it } }
    (seen.firstOrNull { it.second.fp == lastFp } ?: seen.firstOrNull())?.let { return NextLink.Connect(it.first) }
    val saved = paired.mapNotNull { p -> p.address?.let(LanAddress::parse)?.let { (h, port) -> p to FoundPc(p.name, h, port) } }
        .sortedBy { if (it.first.fp == lastFp) 0 else 1 }
    if (saved.isNotEmpty()) return NextLink.Connect(saved[Math.floorMod(turn, saved.size)].second)
    return if (paired.isEmpty() && found.isNotEmpty()) NextLink.NeedsCode else NextLink.Search
}

/** A PC address typed by the person or saved with a pairing: host or host:port, local network only. */
internal object LanAddress {
    const val DEFAULT_PORT = 8765
    private val ipv4 = Regex("""\d{1,3}(\.\d{1,3}){3}""")
    private val name = Regex("""[A-Za-z0-9]([A-Za-z0-9-]{0,62})(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}))*""")

    /** "192.168.1.20", "192.168.1.20:8765", "gaming-pc.local", "[fe80::1]:8765", "fe80::1" -> host and port. */
    fun parse(typed: String): Pair<String, Int>? {
        val s = typed.trim()
        if (s.isEmpty()) return null
        val (host, portText) = when {
            s.startsWith("[") -> {
                val end = s.indexOf(']')
                if (end < 0) return null
                val rest = s.substring(end + 1)
                if (rest.isNotEmpty() && !rest.startsWith(":")) return null
                s.substring(1, end) to rest.removePrefix(":").ifEmpty { null }
            }
            s.count { it == ':' } == 1 -> s.substringBefore(':') to s.substringAfter(':')
            else -> s to null                              // no port, or a bare IPv6 literal
        }
        val port = portText?.let { it.toIntOrNull() ?: return null } ?: DEFAULT_PORT
        if (port !in 1..65535 || host.isEmpty()) return null
        if (!(host.contains(':') || ipv4.matches(host) || name.matches(host))) return null
        return host to port
    }

    fun format(host: String, port: Int): String = if (host.contains(':')) "[$host]:$port" else "$host:$port"

    /**
     * Only the local network: a private / link-local literal, or a name that is local by its form
     * (`name.local` or a single label). Public addresses and internet names are refused.
     */
    fun isLocal(host: String): Boolean = when {
        host.contains(':') -> literal(host)?.let(::isLocal) ?: false
        ipv4.matches(host) -> literal(host)?.let(::isLocal) ?: false
        else -> host.endsWith(".local", ignoreCase = true) || !host.contains('.')
    }

    fun isLocal(a: InetAddress): Boolean = when (a) {
        is Inet4Address -> a.isSiteLocalAddress || a.isLinkLocalAddress
        is Inet6Address -> a.isLinkLocalAddress || a.isSiteLocalAddress || (a.address[0].toInt() and 0xfe) == 0xfc
        else -> false
    }

    /** A literal address without any name lookup (InetAddress.getByName does not resolve literals). */
    private fun literal(host: String): InetAddress? =
        if (host.contains(':') || (ipv4.matches(host) && host.split('.').all { it.toInt() <= 255 }))
            runCatching { InetAddress.getByName(host.substringBefore('%')) }.getOrNull()
        else null
}

/** One network as the system reports it, reduced to what matters for the PC link. */
internal data class NetEntry(val wifi: Boolean, val ethernet: Boolean, val vpn: Boolean, val iface: String, val addresses: List<InetAddress>)

/**
 * What a network change must change to matter: Wi-Fi, Ethernet and VPN networks and their IPv4 addresses.
 * Mobile data and the rotating temporary IPv6 addresses are left out; they never carry the PC link.
 */
internal fun lanSignature(nets: List<NetEntry>): String = nets
    .filter { it.wifi || it.ethernet || it.vpn }
    .map { n ->
        val kind = listOfNotNull("wifi".takeIf { n.wifi }, "eth".takeIf { n.ethernet }, "vpn".takeIf { n.vpn }).joinToString(",")
        "$kind:${n.iface}:" + n.addresses.filterIsInstance<Inet4Address>().map { it.hostAddress.orEmpty() }.sorted().joinToString(",")
    }.sorted().joinToString("|")

/** The open link survives a network change when its own local address is still on a Wi-Fi/Ethernet network. */
internal fun linkAddressStillPresent(local: InetAddress?, nets: List<NetEntry>): Boolean =
    local != null && nets.any { (it.wifi || it.ethernet) && !it.vpn && local in it.addresses }

/**
 * Remembers the last plain socket it made. OkHttp's WebSocket replaces any EventListener with NONE, but it does use the
 * client's socket factory, so this is where the link's own local address can be read.
 */
internal class RecordingSocketFactory : SocketFactory() {
    @Volatile var last: Socket? = null
    private fun keep(s: Socket) = s.also { last = it }
    override fun createSocket(): Socket = keep(Socket())
    override fun createSocket(host: String?, port: Int): Socket = keep(Socket(host, port))
    override fun createSocket(host: String?, port: Int, localHost: InetAddress?, localPort: Int): Socket =
        keep(Socket(host, port, localHost, localPort))
    override fun createSocket(host: InetAddress?, port: Int): Socket = keep(Socket(host, port))
    override fun createSocket(address: InetAddress?, port: Int, localAddress: InetAddress?, localPort: Int): Socket =
        keep(Socket(address, port, localAddress, localPort))
}
