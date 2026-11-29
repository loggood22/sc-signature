package com.minitools.scsignature

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.SystemClock
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.SocketTimeoutException
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.Base64
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLServerSocket
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager

/*
 * The PC -> device fallback (docs/PROTOCOL.md "Fallback: the PC connects to the device").
 *
 * When the device cannot reach the PC's listener (the PC's firewall on a "Public" network, a declined
 * administrator prompt, a VPN), AppState opens this listener: a TLS WebSocket server on the physical Wi-Fi /
 * Ethernet address, announced as _scsig-device._tcp and answering the PC's nonce-bound UDP probe. The PC
 * connects as a TLS client with its own certificate. Then the very same login runs as on the PC's listener
 * (LinkLogin): with the code typed on this device, or with a saved pairing whose PC certificate matches.
 * Nothing else is accepted, nothing is sent before that, and the person never sees which way it went.
 */

internal fun isVirtualLanInterface(name: String): Boolean {
    val n = name.lowercase()
    return listOf("tun", "tap", "ppp", "vpn", "wg", "tailscale", "ipsec", "dummy", "loopback")
        .any { marker -> marker in n }
}

/** Prefer Android's physical Wi-Fi/Ethernet interface over a full-tunnel VPN's private address. */
internal fun preferredPhysicalLanAddress(candidates: List<Pair<String, String>>): Pair<String, String>? =
    candidates.filterNot { isVirtualLanInterface(it.first) }.minByOrNull { (name, _) ->
        val n = name.lowercase()
        when {
            n.startsWith("wlan") || "wifi" in n || "wi-fi" in n -> 0
            n.startsWith("eth") -> 1
            else -> 2
        }
    }

private const val DIRECT_DISCOVERY_PORT = 47654
private const val DIRECT_DISCOVERY_MAGIC = "SCSIG_DISCOVER_V1 "
/** the listener protocol: 3 = the pairing-code login (0.5.1); 0.4.x listeners (2) spoke the comparison protocol */
internal const val LISTENER_PROTOCOL = 3

internal fun directDiscoveryNonce(request: String): String? = request
    .takeIf { it.startsWith(DIRECT_DISCOVERY_MAGIC) }
    ?.removePrefix(DIRECT_DISCOVERY_MAGIC)
    ?.takeIf { it.matches(Regex("[0-9a-f]{32}")) }

internal fun directDiscoveryReply(request: String, name: String, port: Int, id: String): String? {
    val nonce = directDiscoveryNonce(request) ?: return null
    if (port !in 1..65535 || !id.matches(Regex("[0-9a-f]{16}"))) return null
    return Wire.json.encodeToString(JsonObject.serializer(), JsonObject(linkedMapOf(
        "type" to JsonPrimitive("scsig_device_v1"),
        "v" to JsonPrimitive(1),
        "proto" to JsonPrimitive(LISTENER_PROTOCOL),
        "nonce" to JsonPrimitive(nonce),
        "name" to JsonPrimitive(name.take(80)),
        "port" to JsonPrimitive(port),
        "id" to JsonPrimitive(id),
    )))
}

/**
 * One PC connected to the device listener: a WebSocket over TLS, after the upgrade. Messages are read on the
 * session's own thread; [send] writes on a small sender thread (never on Android's main thread).
 */
internal class ReverseSession(
    private val socket: SSLSocket,
    private val input: BufferedInputStream,
    private val output: BufferedOutputStream,
    /** SHA-256 of the PC's TLS client certificate */
    val pcFp: String,
) : LinkChannel {
    @Volatile var onMessage: (String) -> Unit = {}
    @Volatile var onClosed: () -> Unit = {}
    private val open = AtomicBoolean(true)
    private val sender = Executors.newSingleThreadExecutor { task -> Thread(task, "scsig-reverse-send").apply { isDaemon = true } }

    val peer: InetAddress get() = socket.inetAddress
    val localAddress: InetAddress? get() = socket.localAddress

    override fun send(text: String): Boolean {
        if (!open.get()) return false
        return try {
            sender.execute {
                try { WsFrames.writeText(output, text) } catch (e: Exception) { close() }
            }
            true
        } catch (e: Exception) {
            false
        }
    }

    override fun close() {
        if (!open.getAndSet(false)) return
        try { socket.close() } catch (_: Exception) {}
        sender.shutdown()
    }

    /** The read loop; returns when the PC or this device closes the socket. */
    fun run() {
        try {
            while (open.get()) onMessage(WsFrames.read(input, output))
        } catch (_: Exception) {
        } finally {
            close()
            onClosed()
        }
    }

    fun loggedIn() {
        // The PC sends a status heartbeat every 2 s once logged in: 30 s of silence is a dead link.
        runCatching { socket.soTimeout = 30_000 }
    }
}

/**
 * The TLS WebSocket server itself, without anything Android: testable on the JVM against the real PC
 * connector (tools/reverse_test_pc.py). [admit] is called on the session's thread, after the TLS handshake
 * and the WebSocket upgrade, before any message is read; false = closed at once, nothing sent.
 */
internal class DeviceLinkServer(
    private val identity: KeyStore,
    private val password: CharArray,
    private val bind: InetAddress,
    private val admit: (ReverseSession) -> Boolean,
    private val log: (String) -> Unit = {},
) {
    companion object {
        /** the PC's first data (catalogue) is the largest message; commands are tiny */
        const val MAX_MESSAGE = 1024 * 1024
        private const val MAX_SESSIONS = 4
    }

    private val running = AtomicBoolean(false)
    private val sessions = AtomicInteger(0)
    @Volatile private var server: SSLServerSocket? = null
    val port: Int get() = server?.localPort ?: 0

    fun start() {
        if (!running.compareAndSet(false, true)) return
        val kmf = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply { init(identity, password) }
        // The PC's certificate is self-signed; the handshake only requires that there is one. Who it is
        // (the pinned PC, or any PC when a code was typed) is decided by fingerprint in [admit].
        val trust = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) {
                if (chain.isEmpty()) throw CertificateException("PC certificate missing")
            }
            override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) =
                throw CertificateException("server role only")
            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
        val ssl = SSLContext.getInstance("TLS").apply { init(kmf.keyManagers, arrayOf(trust), SecureRandom()) }
        server = (ssl.serverSocketFactory.createServerSocket(0, 16, bind) as SSLServerSocket).apply {
            enabledProtocols = enabledProtocols.filter { it == "TLSv1.2" || it == "TLSv1.3" }.toTypedArray()
            needClientAuth = true
        }
        Thread({ acceptLoop() }, "scsig-reverse").apply { isDaemon = true; start() }
    }

    /** Stops listening; sessions already logged in stay up (AppState closes them itself). */
    fun stop() {
        running.set(false)
        try { server?.close() } catch (_: Exception) {}
        server = null
    }

    private fun acceptLoop() {
        while (running.get()) {
            val socket = try { server?.accept() as? SSLSocket ?: break } catch (e: Exception) { break }
            if (sessions.incrementAndGet() > MAX_SESSIONS) {
                sessions.decrementAndGet()
                runCatching { socket.close() }
                continue
            }
            Thread({
                try { session(socket) } finally { sessions.decrementAndGet() }
            }, "scsig-reverse-session").apply { isDaemon = true; start() }
        }
    }

    private fun session(socket: SSLSocket) {
        try {
            socket.soTimeout = 15_000                      // handshake and login: the PC answers at once
            socket.startHandshake()
            val pcCert = socket.session.peerCertificates.firstOrNull() as? X509Certificate
            if (pcCert == null) {
                log("fallback session refused: no PC certificate")
                socket.close()
                return
            }
            val input = BufferedInputStream(socket.inputStream)
            val output = BufferedOutputStream(socket.outputStream)
            WsFrames.upgrade(input, output)
            val session = ReverseSession(socket, input, output, Pairing.sha256Hex(pcCert.encoded))
            if (!admit(session)) {
                log("fallback session refused: no code typed and not the paired PC")
                session.close()
                return
            }
            session.run()
        } catch (e: Exception) {
            log("fallback session failed: ${e.javaClass.simpleName}")
            runCatching { socket.close() }
        }
    }
}

/** Minimal server-side WebSocket (RFC 6455): the upgrade, masked client frames in, unmasked frames out. */
internal object WsFrames {
    fun upgrade(input: BufferedInputStream, output: BufferedOutputStream) {
        val lines = mutableListOf<String>()
        for (ignored in 0 until 80) {
            val line = readLine(input)
            if (line.isEmpty()) break
            lines += line
        }
        require(lines.firstOrNull()?.startsWith("GET /pc ") == true) { "wrong path" }
        val headers = lines.drop(1).mapNotNull { line ->
            val at = line.indexOf(':'); if (at < 1) null else line.substring(0, at).lowercase() to line.substring(at + 1).trim()
        }.toMap()
        require(headers["origin"] == null && headers["upgrade"]?.lowercase() == "websocket") { "not the PC app" }
        val key = headers["sec-websocket-key"] ?: error("WebSocket key missing")
        val accept = Base64.getEncoder().encodeToString(MessageDigest.getInstance("SHA-1")
            .digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").toByteArray(Charsets.UTF_8)))
        synchronized(output) {
            output.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
                "Sec-WebSocket-Accept: $accept\r\n\r\n").toByteArray(Charsets.UTF_8)); output.flush()
        }
    }

    private fun readLine(input: BufferedInputStream): String {
        val bytes = ArrayList<Byte>()
        while (bytes.size < 4096) {
            val b = input.read(); if (b < 0) error("closed")
            if (b == 10) break
            if (b != 13) bytes += b.toByte()
        }
        return bytes.toByteArray().toString(Charsets.UTF_8)
    }

    /** The next text message; pings are answered, pongs skipped, close / anything else ends the session. */
    fun read(input: BufferedInputStream, output: BufferedOutputStream): String {
        while (true) {
            val a = input.read(); val b = input.read(); if (a < 0 || b < 0) error("closed")
            val opcode = a and 0x0f
            var lengthLong = (b and 0x7f).toLong()
            if (lengthLong == 126L) {
                val hi = input.read(); val lo = input.read(); require(hi >= 0 && lo >= 0)
                lengthLong = ((hi shl 8) or lo).toLong()
            } else if (lengthLong == 127L) {
                lengthLong = 0
                repeat(8) {
                    val next = input.read(); require(next >= 0)
                    lengthLong = (lengthLong shl 8) or next.toLong()
                }
            }
            require((a and 0x80) != 0 && lengthLong in 0..DeviceLinkServer.MAX_MESSAGE.toLong() && (b and 0x80) != 0)
            val length = lengthLong.toInt()
            val mask = ByteArray(4).also { readFully(input, it) }
            val body = ByteArray(length).also { readFully(input, it) }
            body.indices.forEach { body[it] = (body[it].toInt() xor mask[it % 4].toInt()).toByte() }
            when (opcode) {
                1 -> return body.toString(Charsets.UTF_8)
                8 -> error("closed")
                9 -> writeRaw(output, 0x8a, body) // pong: keeps the PC's WebSocket heartbeat alive
                10 -> Unit
                else -> error("unsupported frame")
            }
        }
    }

    private fun readFully(input: BufferedInputStream, body: ByteArray) {
        var at = 0
        while (at < body.size) {
            val n = input.read(body, at, body.size - at)
            if (n < 0) error("closed")
            at += n
        }
    }

    fun writeText(output: BufferedOutputStream, text: String) = writeRaw(output, 0x81, text.toByteArray(Charsets.UTF_8))

    private fun writeRaw(output: BufferedOutputStream, first: Int, body: ByteArray) {
        require(body.size <= DeviceLinkServer.MAX_MESSAGE)
        synchronized(output) {
            output.write(first)
            when {
                body.size < 126 -> output.write(body.size)
                body.size <= 0xffff -> { output.write(126); output.write(body.size shr 8); output.write(body.size and 255) }
                else -> { output.write(127); for (shift in 56 downTo 0 step 8) output.write(((body.size.toLong() shr shift) and 255).toInt()) }
            }
            output.write(body); output.flush()
        }
    }
}

/**
 * Android's part of the fallback: the device identity, the physical LAN address, the NSD announcement and the
 * UDP responder around a [DeviceLinkServer]. Open only while AppState wants it (listenerWanted).
 */
internal class ReverseListener(
    private val ctx: Context,
    private val admit: (ReverseSession) -> Boolean,
    private val log: (String) -> Unit,
) {
    companion object {
        const val SERVICE = "_scsig-device._tcp"
        private const val ALIAS = "scsig-device-tls-v5"

        /** This device's listener certificate fingerprint (made once, kept in the app's no-backup storage). */
        fun fingerprint(ctx: Context): String? = runCatching {
            Pairing.sha256Hex(LocalTlsIdentity.load(ctx, ALIAS).getCertificate(ALIAS).encoded)
        }.getOrNull()
    }

    private val running = AtomicBoolean(false)
    private var server: DeviceLinkServer? = null
    private var registration: NsdManager.RegistrationListener? = null
    @Volatile private var discoverySocket: DatagramSocket? = null
    private var multicastLock: WifiManager.MulticastLock? = null
    private var lastDirectDiscoveryEventMs = 0L
    private val nsd = ctx.getSystemService(NsdManager::class.java)
    val isOpen: Boolean get() = running.get()

    fun start(): Boolean {
        if (!running.compareAndSet(false, true)) return true
        return try {
            val (identity, password) = LocalTlsIdentity.loadWithPassword(ctx, ALIAS)
            val fingerprint = Pairing.sha256Hex(identity.getCertificate(ALIAS).encoded)
            val bindAddress = physicalLanAddress() ?: error("no physical Wi-Fi/Ethernet address")
            val srv = DeviceLinkServer(identity, password, bindAddress, admit, log)
            srv.start()
            server = srv
            register(srv.port, bindAddress.hostAddress ?: error("missing LAN address"), fingerprint)
            startDirectDiscovery(bindAddress, srv.port, fingerprint)
            log("fallback listener open: announced on the physical LAN")
            true
        } catch (e: Exception) {
            log("fallback listener unavailable: ${e.javaClass.simpleName}")
            stop(); false
        }
    }

    /** Stops listening and announcing; a session already logged in is not touched. */
    fun stop() {
        val wasRunning = running.getAndSet(false)
        server?.stop()
        server = null
        try { discoverySocket?.close() } catch (_: Exception) {}
        discoverySocket = null
        multicastLock?.let { runCatching { if (it.isHeld) it.release() } }
        multicastLock = null
        registration?.let { try { nsd?.unregisterService(it) } catch (_: Exception) {} }
        registration = null
        if (wasRunning) log("fallback listener closed")
    }

    private fun register(port: Int, address: String, fingerprint: String) {
        val info = NsdServiceInfo().apply {
            serviceName = "SC Signature — ${Build.MODEL ?: "Android"}"
            serviceType = SERVICE
            setPort(port)
            setAttribute("v", LISTENER_PROTOCOL.toString())
            setAttribute("path", "/pc")
            setAttribute("tls", "1")
            setAttribute("id", fingerprint.take(16))
            setAttribute("name", Build.MODEL ?: "Android")
            setAttribute("address", address)
        }
        val listener = object : NsdManager.RegistrationListener {
            override fun onServiceRegistered(serviceInfo: NsdServiceInfo) = Unit
            override fun onRegistrationFailed(serviceInfo: NsdServiceInfo, errorCode: Int) {
                log("fallback announcement failed code=$errorCode; UDP discovery still answers")
            }
            override fun onServiceUnregistered(serviceInfo: NsdServiceInfo) = Unit
            override fun onUnregistrationFailed(serviceInfo: NsdServiceInfo, errorCode: Int) = Unit
        }
        registration = listener
        nsd?.registerService(info, NsdManager.PROTOCOL_DNS_SD, listener)
    }

    private fun startDirectDiscovery(bindAddress: Inet4Address, port: Int, fingerprint: String) {
        var socket: DatagramSocket? = null
        try {
            val wifi = ctx.applicationContext.getSystemService(WifiManager::class.java)
            multicastLock = wifi?.createMulticastLock("scsig-direct-discovery")?.apply {
                setReferenceCounted(false)
                acquire()
            }
            socket = DatagramSocket(null).apply {
                reuseAddress = true
                broadcast = true
                soTimeout = 1000
                bind(InetSocketAddress(DIRECT_DISCOVERY_PORT))
            }
            val activeSocket = socket
            val cm = ctx.getSystemService(ConnectivityManager::class.java)
            @Suppress("DEPRECATION")
            val physical = cm?.allNetworks?.firstOrNull { network ->
                val caps = cm.getNetworkCapabilities(network)
                val links = cm.getLinkProperties(network)?.linkAddresses.orEmpty()
                caps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == false &&
                    links.any { it.address == bindAddress }
            }
            physical?.bindSocket(activeSocket)
            discoverySocket = activeSocket
            Thread({ directDiscoveryLoop(activeSocket, port, fingerprint) }, "scsig-direct-discovery").apply {
                isDaemon = true
                start()
            }
        } catch (e: Exception) {
            log("fallback UDP discovery unavailable: ${e.javaClass.simpleName}")
            try { socket?.close() } catch (_: Exception) {}
            discoverySocket = null
            multicastLock?.let { runCatching { if (it.isHeld) it.release() } }
            multicastLock = null
        }
    }

    private fun directDiscoveryLoop(socket: DatagramSocket, port: Int, fingerprint: String) {
        val buffer = ByteArray(768)
        while (running.get() && socket === discoverySocket) {
            try {
                val packet = DatagramPacket(buffer, buffer.size)
                socket.receive(packet)
                val source = packet.address as? Inet4Address ?: continue
                if (!source.isSiteLocalAddress || source.isLoopbackAddress || packet.length > 128) continue
                val request = String(packet.data, packet.offset, packet.length, Charsets.UTF_8)
                val reply = directDiscoveryReply(request, Build.MODEL ?: "Android", port, fingerprint.take(16)) ?: continue
                val bytes = reply.toByteArray(Charsets.UTF_8)
                socket.send(DatagramPacket(bytes, bytes.size, source, packet.port))
                val now = SystemClock.elapsedRealtime()
                if (now - lastDirectDiscoveryEventMs >= 30_000L) {
                    lastDirectDiscoveryEventMs = now
                    log("answered the PC's local discovery")
                }
            } catch (_: SocketTimeoutException) {
                // wake up regularly so stop() never waits on a receive call
            } catch (e: Exception) {
                if (running.get() && socket === discoverySocket) log("fallback UDP discovery failed: ${e.javaClass.simpleName}")
            }
        }
    }

    private fun physicalLanAddress(): Inet4Address? {
        val candidates = NetworkInterface.getNetworkInterfaces().toList()
            .filter { runCatching { it.isUp && !it.isLoopback && !it.isVirtual }.getOrDefault(false) }
            .flatMap { nic -> nic.inetAddresses.toList().filterIsInstance<Inet4Address>()
                .filter { it.isSiteLocalAddress }.map { nic.name to it } }
        val address = preferredPhysicalLanAddress(candidates.map { it.first to (it.second.hostAddress ?: "") }) ?: return null
        return candidates.firstOrNull { it.first == address.first && it.second.hostAddress == address.second }?.second
    }
}
