package com.minitools.scsignature

import android.content.Context
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import okhttp3.Dns
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.net.ConnectException
import java.net.InetAddress
import java.net.NoRouteToHostException
import java.net.Proxy
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.security.SecureRandom
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLException

sealed class Phase {
    data object Idle : Phase()
    data object Searching : Phase()
    data class Connecting(val name: String) : Phase()
    data class Connected(val name: String) : Phase()
    /** Not paired / wrong code / removed on the PC: the reason in words; the app does not retry on its own. */
    data class NeedsPairing(val why: String) : Phase()
    data object Demo : Phase()
    data class Failed(val error: String) : Phase()
}

internal fun shouldShowVpnLanHint(failures: Int): Boolean = failures >= 2

/**
 * Finds the PC client (NSD `_scsig._tcp`, a typed host[:port] or the address saved with a pairing), connects by
 * TLS WebSocket (wss://…/ws), pairs once with the code shown on the PC or logs in with the token of that pairing
 * (pinned to the PC's certificate, docs/PROTOCOL.md "Connection"), then listens. When that direction gives no
 * link for a few seconds (the PC's firewall, a VPN), the device also opens its listener (ReverseListener) and
 * the PC connects to it; the same login runs on that socket (LinkLogin). The person never chooses a direction. The only things it ever sends after that are
 * `command` (one tap = one message, the PC presses the bound key once or refuses), plus a paired-device
 * `set_channel` settings message. Channel selection never grants or sends game input.
 * All state lives here as Compose state; network callbacks are posted to the main thread.
 */
class AppState(private val ctx: Context) {
    companion object {
        // holds only the application context, which lives as long as the process anyway
        @android.annotation.SuppressLint("StaticFieldLeak")
        private var instance: AppState? = null

        /**
         * One state per process: an Activity re-created by the system (a configuration change the manifest does not
         * handle, or the system restoring the task) reuses it instead of building a second link, discovery and threads.
         * Main thread only.
         */
        fun shared(ctx: Context): AppState = instance ?: AppState(ctx.applicationContext).also { instance = it }

        private const val LINK_TAG = "SCSIG-LINK"
        private const val CONNECT_TIMEOUT_MS = 15_000L
        private const val SUPERVISOR_MS = 3_000L
        private const val DISCOVERY_REFRESH_MS = 30_000L
        /** no PC seen by discovery for this long: say so and offer the address field */
        private const val NOT_FOUND_AFTER_MS = 8_000L
        private val SAFE_LINK_REASONS = setOf(
            "hello_expected", "not_paired", "bad_code", "pairing_closed", "code_expired", "revoked", "too_many_devices",
        )
    }

    private val prefs = ctx.getSharedPreferences("scsig", Context.MODE_PRIVATE)

    /** Off the main thread: the listener identity (made once: an RSA key), opening / closing the listener. */
    private val io = Executors.newSingleThreadExecutor { task -> Thread(task, "scsig-link-io").apply { isDaemon = true } }
    /** this device's listener certificate, sent with the login so the PC can pin it for the fallback */
    @Volatile private var listenerFp: String? = null

    init {
        io.execute { listenerFp = ReverseListener.fingerprint(ctx) }
    }
    var showActivity by mutableStateOf(prefs.getBoolean("showActivity", true))
        private set
    fun updateActivity(value: Boolean) {
        showActivity = value
        prefs.edit().putBoolean("showActivity", value).apply()
    }
    var receivedTelemetryMs = 0L
        private set
    var autoRouteEnabled by mutableStateOf(prefs.getBoolean("autoRoutingEnabled", true)); private set

    /** The Fankit Agreement 2g notice was shown once (at the first start); it lives in About from then on. */
    var firstStartNoticeSeen by mutableStateOf(prefs.getBoolean("fankitNoticeSeen", false)); private set
    fun markFirstStartNoticeSeen() {
        firstStartNoticeSeen = true
        prefs.edit().putBoolean("fankitNoticeSeen", true).apply()
    }

    fun updateAutoRouting(enabled: Boolean) {
        autoRouteEnabled = enabled
        prefs.edit().putBoolean("autoRoutingEnabled", enabled).apply()
        if (enabled) resumeAuto()
    }

    /** The PC's mode before the latest edge (on foot <-> in a seat is told from it). */
    var routePrevious by mutableStateOf<String?>(null); private set

    /** A tap on AUTO: drop the hand-picked hold and go to the current mode's tab at once. */
    fun resumeAuto() {
        if (autoRouteEnabled && modeTab != null) { routePrevious = modeTab; modeSeq += 1 }
    }
    private val main = Handler(Looper.getMainLooper())
    var helpImproveEnabled by mutableStateOf(prefs.getBoolean("helpImproveEnabled", false)); private set
    private val connectionDiagnostics = ConnectionDiagnostics(ctx, helpImproveEnabled)

    /** Connection summaries only: never pass a pairing code, token, proof, key, nonce, or certificate id. */
    private fun link(message: String) {
        if (helpImproveEnabled) Log.i(LINK_TAG, message)
        connectionDiagnostics.add(message)
    }

    fun updateHelpImprove(enabled: Boolean) {
        helpImproveEnabled = enabled
        prefs.edit().putBoolean("helpImproveEnabled", enabled).apply()
        connectionDiagnostics.setEnabled(enabled)
    }
    private fun safeLinkReason(reason: String?): String = when {
        reason.isNullOrEmpty() -> "none"
        reason != null && reason in SAFE_LINK_REASONS -> reason
        else -> "peer_supplied"
    }

    var phase by mutableStateOf<Phase>(Phase.Idle); private set
    var found by mutableStateOf(listOf<FoundPc>()); private set
    var scan by mutableStateOf<ScanPayload?>(null); private set
    var history by mutableStateOf(listOf<ScanPayload>()); private set
    var telemetry by mutableStateOf<Telemetry?>(null); private set
    var availableChannels by mutableStateOf(listOf<ChannelInfo>()); private set
    var activeChannel by mutableStateOf<ChannelInfo?>(null); private set
    var protocolVersion by mutableStateOf(3)
        private set
    val supportsV4: Boolean get() = phase is Phase.Demo || protocolVersion >= 4
    var controls by mutableStateOf<ControlsCatalogue?>(null); private set
    /** the tab most recently requested by the PC, and a counter that changes on every `mode` event */
    var modeOperator by mutableStateOf<String?>(null); private set
    var modeTab by mutableStateOf<String?>(null); private set
    var modeSeq by mutableIntStateOf(0); private set
    private var firstModeAfterHello = true
    /** Current location and ship identity used by the three public tabs. */
    internal var navigation by mutableStateOf(CockpitNavigation()); private set

    /** Out of every seat there is no current ship; passenger and turret seats remain in the ship. */
    fun onFoot(): Boolean = telemetry?.context in setOf("on_foot", "eva")

    fun unavailable(tab: String): Boolean = !navigation.permits(tab) || (onFoot() && tab == "ship")
    var lastResult by mutableStateOf<CommandResult?>(null); private set
    var lastMessageMs by mutableLongStateOf(0L); private set
    var serverName by mutableStateOf<String?>(null); private set

    fun connectionDiagnosticReport(): String = connectionDiagnostics.report(listOf(
        "app version" to BuildConfig.VERSION_NAME,
        "device" to "${Build.MANUFACTURER} ${Build.MODEL}",
        "android" to "${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT})",
        "phase" to phase.javaClass.simpleName,
        "paired PCs" to paired.size.toString(),
        "discovered PCs" to found.size.toString(),
        "VPN detected" to if (vpnActive()) "yes" else "no",
        "local link failures this run" to localLinkFailures.toString(),
        "VPN/LAN warning shown" to if (localNetworkBlockedHint) "yes" else "no",
    ))

    // pairing (docs/PROTOCOL.md): the PCs this device is paired with, and a code typed for the next connection
    private val pairingStore = PairingStore(ctx)
    var paired by mutableStateOf(pairingStore.load()); private set
    private var pendingCode by mutableStateOf<String?>(null)
    val hasPairing: Boolean get() = paired.isNotEmpty()

    // settings (persisted)
    var demo by mutableStateOf(prefs.getBoolean("demo", false)); private set
    /** In-memory capture mode. It is intentionally not persisted with ordinary Settings → Demo data. */
    private var demoPlayback = DemoPlayback.LOOP
    private var demoSeed = DemoTourGenerator.DEFAULT_SEED
    val frozenDemo: Boolean get() = demo && demoPlayback == DemoPlayback.SHOT
    var themeOverride by mutableStateOf(prefs.getString("themeOverride", "auto") ?: "auto"); private set
    var instrumentLayout by mutableStateOf(InstrumentLayout.entries.find { it.name == prefs.getString("instrumentLayout", null) } ?: InstrumentLayout.Ribbons); private set
    fun updateInstrumentLayout(value: InstrumentLayout) {
        instrumentLayout = value
        prefs.edit().putString("instrumentLayout", value.name).apply()
    }
    var visualStyle by mutableStateOf(VisualStyles.get(prefs.getString("visualStyle", VisualStyles.FLIGHT)).id); private set
    var masterCautionEnabled by mutableStateOf(prefs.getBoolean("masterCautionEnabled", true)); private set
    var masterCautionBlinking by mutableStateOf(prefs.getBoolean("masterCautionBlinking", true)); private set
    /** English by default; translated resource folders are discovered without changing Kotlin code. */
    val languages = Lang.choices(ctx)
    var language by mutableStateOf(prefs.getString("language", Lang.EN)?.takeIf { it in languages } ?: Lang.EN); private set
    val themes: List<ThemeSpec> = try {
        Themes.parse(ctx.assets.open("themes.json").bufferedReader().use { it.readText() })
    } catch (e: Exception) {
        listOf(ThemeSpec())
    }

    /** Takes effect at once: the demo feed starts or stops and the PC link is rebuilt. */
    fun updateDemo(v: Boolean) {
        if (v == demo) return
        demo = v
        prefs.edit().putBoolean("demo", v).apply()
        if (started) restart()
    }
    fun configureDemo(playback: DemoPlayback, seed: Long = DemoTourGenerator.DEFAULT_SEED) {
        demoPlayback = playback
        demoSeed = seed
    }
    fun updateThemeOverride(v: String) { themeOverride = v; prefs.edit().putString("themeOverride", v).apply() }
    fun updateVisualStyle(v: String) {
        visualStyle = VisualStyles.get(v).id
        prefs.edit().putString("visualStyle", visualStyle).apply()
    }
    fun updateMasterCautionEnabled(v: Boolean) {
        masterCautionEnabled = v; prefs.edit().putBoolean("masterCautionEnabled", v).apply()
    }
    fun updateMasterCautionBlinking(v: Boolean) {
        masterCautionBlinking = v; prefs.edit().putBoolean("masterCautionBlinking", v).apply()
    }
    fun updateLanguage(v: String) {
        val l = if (v in languages) v else Lang.EN
        language = l; prefs.edit().putString("language", l).apply()
    }

    /** Text made here (connection errors, refusals) in the interface language of the moment. */
    private fun tr(id: Int, vararg args: Any): String = Lang.resources(ctx, language).getString(id, *args)
    fun setDemoShip(manufacturer: String?, ship: String?) {
        prefs.edit().apply {
            if (manufacturer != null) putString("demoManufacturer", manufacturer)
            if (ship != null) putString("demoShip", ship)
        }.apply()
    }

    /** Theme: the owner's choice, else the PC's theme id for the ship, else by manufacturer / class prefix. */
    fun themeSpec(): ThemeSpec {
        if (onFoot()) return Themes.forVehicle(themes, null, null, null)   // no ship is "mine" on foot
        if (themeOverride != "auto") themes.firstOrNull { it.id == themeOverride }?.let { return it }
        val v = telemetry?.vehicle
        return Themes.forVehicle(themes, v?.theme, v?.manufacturerName ?: v?.manufacturer, v?.className)
    }

    // ------------------------------------------------------------ lifecycle

    private var started = false
    private var attemptStartedMs = 0L
    private var discoveryStartedMs = 0L
    private var localLinkFailures = 0
    var localNetworkBlockedHint by mutableStateOf(false); private set

    private fun noteLocalLinkFailure() {
        localLinkFailures += 1
        if (shouldShowVpnLanHint(localLinkFailures) && !localNetworkBlockedHint) {
            localNetworkBlockedHint = true
            link("repeated local link failures: VPN kill switch or LAN filtering may be blocking the connection")
        }
    }

    private fun clearLocalLinkFailures() {
        localLinkFailures = 0
        localNetworkBlockedHint = false
    }

    /**
     * NSD and a WebSocket callback can both go quiet on some Android/VPN combinations. This supervisor runs for
     * as long as the activity is visible (in demo mode it only idles): a failed attempt is never a terminal state.
     */
    private val connectionSupervisor = object : Runnable {
        override fun run() {
            if (!started) return
            if (!demo) superviseLink()
            main.postDelayed(this, SUPERVISOR_MS)
        }
    }

    private fun superviseLink() {
        val now = SystemClock.elapsedRealtime()
        if (socket != null && live == null && attemptStartedMs > 0L && now - attemptStartedMs >= CONNECT_TIMEOUT_MS) {
            link("connection watchdog cancelled a stuck attempt")
            noteLocalLinkFailure()
            socket?.cancel()
            disconnectForward()
            lost(tr(R.string.err_pc_unreachable))
        }
        if (pendingCode != null && now - pendingSinceMs >= PAIR_SEARCH_MS) pairingTimedOut()
        pcNotFound = live == null && found.isEmpty() && searchSinceMs > 0L && now - searchSinceMs >= NOT_FOUND_AFTER_MS
        updateListener()
        if (socket == null && live == null) {
            connectNext()
            if (now - discoveryStartedMs >= DISCOVERY_REFRESH_MS) {
                link("refreshing idle network discovery")
                stopBrowse()
                browse()
            }
        }
    }

    private val connectivity = ctx.getSystemService(ConnectivityManager::class.java)
    private var networkCallbackRegistered = false
    private var networkSignature = ""

    private fun vpnActive(): Boolean = connectivity?.allNetworks.orEmpty().any { network ->
        connectivity?.getNetworkCapabilities(network)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true
    }

    private fun networks(): List<NetEntry> = connectivity?.allNetworks.orEmpty().map { network ->
        val caps = connectivity?.getNetworkCapabilities(network)
        val links = connectivity?.getLinkProperties(network)
        NetEntry(
            wifi = caps?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true,
            ethernet = caps?.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) == true,
            vpn = caps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true,
            iface = links?.interfaceName.orEmpty(),
            addresses = links?.linkAddresses?.map { it.address }.orEmpty(),
        )
    }

    private val recoverNetwork = Runnable {
        if (!started || demo) return@Runnable
        if (phase is Phase.Connected && linkAddressStillPresent(linkLocalAddress, networks())) {
            link("network changed; the PC link's own address is unchanged, keeping the link")
            stopBrowse()
            browse()
            return@Runnable
        }
        link("network topology changed: rebuilding discovery and reconnecting now")
        disconnectAll()
        closeListener()                       // reopened on the new address if still wanted
        tryingSinceMs = SystemClock.elapsedRealtime()
        searchSinceMs = tryingSinceMs
        stopBrowse()
        foundPcs.clear()
        found = emptyList()
        browse()
        if (phase !is Phase.NeedsPairing) phase = Phase.Searching
        main.postDelayed({ if (started && !demo) connectNext() }, 100)
    }
    private val networkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) = scheduleNetworkRecovery()
        override fun onLost(network: Network) = scheduleNetworkRecovery()
        override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) = scheduleNetworkRecovery()
        override fun onLinkPropertiesChanged(network: Network, links: LinkProperties) = scheduleNetworkRecovery()
    }

    private fun scheduleNetworkRecovery() {
        main.post {
            val next = lanSignature(networks())
            if (next == networkSignature) return@post
            networkSignature = next
            main.removeCallbacks(recoverNetwork)
            main.postDelayed(recoverNetwork, 250)
        }
    }

    private fun registerNetworkCallback() {
        if (networkCallbackRegistered) return
        try {
            networkSignature = lanSignature(networks())
            val builder = NetworkRequest.Builder()
            if (Build.VERSION.SDK_INT >= 30) builder.clearCapabilities()
            else builder.addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            val request = builder.build()
            connectivity?.registerNetworkCallback(request, networkCallback)
            networkCallbackRegistered = connectivity != null
        } catch (e: Exception) {
            link("network callback unavailable: ${e.javaClass.simpleName}")
        }
    }

    private fun unregisterNetworkCallback() {
        main.removeCallbacks(recoverNetwork)
        if (!networkCallbackRegistered) return
        try { connectivity?.unregisterNetworkCallback(networkCallback) } catch (_: Exception) {}
        networkCallbackRegistered = false
        networkSignature = ""
    }

    fun start() {
        started = true
        main.removeCallbacks(connectionSupervisor)
        main.postDelayed(connectionSupervisor, SUPERVISOR_MS)
        if (demo) {
            startDemo()
            return
        }
        stopDemo()
        browse()
        if (phase !is Phase.Connected && phase !is Phase.Connecting) phase = Phase.Searching
        registerNetworkCallback()
        val now = SystemClock.elapsedRealtime()
        if (live == null) tryingSinceMs = now
        searchSinceMs = now
        scheduleListenerCheck()
    }

    fun stop() {
        started = false
        main.removeCallbacks(connectionSupervisor)
        unregisterNetworkCallback()
        stopDemo()
        disconnectAll()
        closeListener()
        stopBrowse()
        tryingSinceMs = 0L
        searchSinceMs = 0L
        if (phase !is Phase.NeedsPairing) phase = Phase.Idle
    }

    fun restart() {
        stop()
        foundPcs.clear()
        found = emptyList()
        phase = Phase.Idle
        start()
    }

    // ------------------------------------------------------------ discovery (NSD)

    private val nsd: NsdManager? = ctx.getSystemService(NsdManager::class.java)
    private var discovery: NsdManager.DiscoveryListener? = null
    private val resolveQueue = ArrayDeque<NsdServiceInfo>()
    private val foundPcs = FoundPcList()
    private var resolving = false
    private val expireLost = object : Runnable {
        override fun run() {
            found = foundPcs.prune()
            scheduleLostExpiry()
        }
    }

    private fun scheduleLostExpiry() {
        main.removeCallbacks(expireLost)
        foundPcs.nextExpiryDelayMs()?.let { main.postDelayed(expireLost, it) }
    }

    private fun browse() {
        if (discovery != null || nsd == null) return
        discoveryStartedMs = SystemClock.elapsedRealtime()
        found = foundPcs.prune()
        scheduleLostExpiry()
        val l = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) {}
            override fun onDiscoveryStopped(serviceType: String) {}
            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                main.post {
                    discovery = null
                    discoveryStartedMs = 0L
                    link("network discovery start failed code=$errorCode; supervisor will retry")
                }
            }
            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {}
            override fun onServiceFound(info: NsdServiceInfo) { main.post { enqueueResolve(info) } }
            override fun onServiceLost(info: NsdServiceInfo) {
                main.post {
                    found = foundPcs.lost(info.serviceName)
                    scheduleLostExpiry()
                }
            }
        }
        discovery = l
        try {
            nsd.discoverServices("_scsig._tcp", NsdManager.PROTOCOL_DNS_SD, l)
        } catch (e: Exception) {
            discovery = null
            discoveryStartedMs = 0L
        }
    }

    private fun stopBrowse() {
        val l = discovery
        discovery = null
        if (l != null) try { nsd?.stopServiceDiscovery(l) } catch (_: Exception) {}
        resolveQueue.clear()
        resolving = false
        main.removeCallbacks(expireLost)
    }

    private fun enqueueResolve(info: NsdServiceInfo) {
        resolveQueue.addLast(info)
        resolveNext()
    }

    @Suppress("DEPRECATION")
    private fun resolveNext() {
        if (resolving || nsd == null) return
        val next = resolveQueue.removeFirstOrNull() ?: return
        resolving = true
        try {
            nsd.resolveService(next, object : NsdManager.ResolveListener {
                override fun onResolveFailed(info: NsdServiceInfo, errorCode: Int) {
                    main.post { resolving = false; resolveNext() }
                }
                override fun onServiceResolved(info: NsdServiceInfo) {
                    val host = info.host?.hostAddress
                    val pcId = try { info.attributes["id"]?.toString(Charsets.UTF_8) } catch (e: Exception) { null }
                    main.post {
                        resolving = false
                        if (host != null) {
                            found = foundPcs.resolved(FoundPc(info.serviceName, host, info.port, pcId))
                            scheduleLostExpiry()
                            if (started && !demo) connectNext()
                        }
                        resolveNext()
                    }
                }
            })
        } catch (e: Exception) {
            resolving = false
            resolveNext()
        }
    }

    // ------------------------------------------------------------ pairing

    /** Typed in Settings; kept after a refusal so a typo is fixed instead of retyped, cleared once paired. */
    var codeDraft by mutableStateOf(""); private set
    var addressDraft by mutableStateOf(""); private set
    fun updateCodeDraft(v: String) { codeDraft = v.uppercase().take(12); if (pendingCode == null) pairOutcome = null }
    fun updateAddressDraft(v: String) { addressDraft = v.trim().take(64) }

    /**
     * What the last "Pair" press came to, shown under the button; null while it is still running or before any.
     * Owner 25.11: "Connection established" only when it is so — set when the PC's hello arrived, never on "sent".
     */
    var pairOutcome by mutableStateOf<PairOutcome?>(null); private set
    /** discovery has seen no PC for a while: say so, and show the address field */
    var pcNotFound by mutableStateOf(false); private set

    /** A code is typed and the device is still looking for / opening the PC to pair with (shown as "Looking for the PC…"). */
    val pairingPending: Boolean get() = pendingCode != null
    private var pendingTarget: FoundPc? = null
    private var pendingSinceMs = 0L
    private var lastPairFailure: String? = null
    private var addressTurn = 0
    private val lastFp: String? get() = prefs.getString("lastPc", null)

    /**
     * Pair with the code from the PC window: with the typed address if there is one, else the chosen PC, else the only
     * PC found. If no PC has answered yet, keep looking for up to [PAIR_SEARCH_MS] (both directions: after
     * [REVERSE_AFTER_MS] the listener for the PC opens too) and pair as soon as one does; then say exactly what
     * happened.
     */
    fun pair(code: String, pc: FoundPc? = null, address: String? = null) {
        val c = Pairing.normalize(code)
        if (c == null) {
            link("code pairing not started: invalid code format")
            phase = Phase.NeedsPairing(tr(R.string.pair_not_a_code))
            return
        }
        var to = pc
        if (!address.isNullOrBlank()) {
            val parsed = LanAddress.parse(address)
            if (parsed == null) {
                link("code pairing not started: address not understood")
                phase = Phase.NeedsPairing(tr(R.string.err_bad_address, address))
                return
            }
            if (!LanAddress.isLocal(parsed.first)) {
                link("code pairing not started: address is not on the local network")
                phase = Phase.NeedsPairing(tr(R.string.err_not_lan_address))
                return
            }
            to = FoundPc(LanAddress.format(parsed.first, parsed.second), parsed.first, parsed.second)
        }
        if (demo) updateDemo(false)
        disconnectAll()
        pendingCode = c
        pendingTarget = to
        pendingSinceMs = SystemClock.elapsedRealtime()
        tryingSinceMs = pendingSinceMs
        lastPairFailure = null
        pairOutcome = null
        phase = Phase.Searching
        link("code pairing requested target=${to?.let { "${it.host}:${it.port}" } ?: "discovered PC"}")
        connectNext()
        scheduleListenerCheck()
    }

    /** Main thread: [PAIR_SEARCH_MS] passed without a link in either direction; name the reason. */
    private fun pairingTimedOut() {
        val why = when (pairTimeout(found.size, pendingTarget != null)) {
            PairTimeout.PC_NOT_FOUND -> { pcNotFound = true; tr(R.string.pair_pc_not_found) }
            PairTimeout.PC_NOT_ANSWERING -> tr(R.string.pair_pc_not_answering)
        }
        link("code pairing gave up: no link in either direction in time")
        disconnectAll()
        pendingCode = null
        pendingTarget = null
        pairOutcome = PairOutcome(false, why)
        phase = Phase.NeedsPairing(why)
        updateListener()
    }

    /** Forget a saved PC. Only when it is the PC of the current link is that link closed; it is never re-joined on its own. */
    fun forget(pc: PairedPc) {
        paired = paired.filterNot { it.fp == pc.fp }
        pairingStore.save(paired)
        if (lastFp == pc.fp) prefs.edit().remove("lastPc").apply()
        link("pairing forgotten on this device")
        if (pinnedTo?.fp == pc.fp) {
            disconnectAll()
            pinnedTo = null
            target = null
            serverName = null
            phase = Phase.Searching
            connectNext()
        }
    }

    /** The one place that decides what to open next (discovery, supervisor, Pair and network recovery all call it). */
    private fun connectNext() {
        if (!started || demo || socket != null || live != null) return
        if (phase is Phase.NeedsPairing && pendingCode == null) return
        if (pendingCode != null && SystemClock.elapsedRealtime() - pendingSinceMs >= PAIR_SEARCH_MS) {
            pairingTimedOut()
            return
        }
        when (val next = nextLink(found, paired, lastFp, pendingCode != null, pendingTarget, addressTurn++)) {
            is NextLink.Connect -> connect(next.pc)
            NextLink.ChoosePc -> {
                pendingCode = null
                phase = Phase.NeedsPairing(tr(R.string.pair_several_pcs))
            }
            NextLink.NeedsCode -> phase = Phase.NeedsPairing(tr(R.string.pair_not_paired_steps))
            NextLink.Search -> if (phase !is Phase.Failed) phase = Phase.Searching
        }
    }

    // ------------------------------------------------------------ connection

    private val baseClient = OkHttpClient.Builder()
        // This client is exclusively for a PC on the physical LAN.  Never inherit Android's VPN
        // or system proxy: it can route a private address into a tunnel and break the LAN link.
        .proxy(Proxy.NO_PROXY)
        // a typed name must resolve to a local-network address, never to the internet
        .dns(object : Dns {
            override fun lookup(hostname: String): List<InetAddress> =
                Dns.SYSTEM.lookup(hostname).filter { LanAddress.isLocal(it) }
                    .ifEmpty { throw UnknownHostException("not on the local network") }
        })
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .pingInterval(10, TimeUnit.SECONDS)
        .build()
    private var socket: WebSocket? = null
    private var target: FoundPc? = null
    private var generation = 0
    private var pinnedTo by mutableStateOf<PairedPc?>(null)
    /** the saved PC of the live link (Settings marks it "connected now") */
    val connectedFp: String? get() = if (phase is Phase.Connected) pinnedTo?.fp else null
    /** the device's own address of the open link, to tell a harmless network change from one that broke it */
    private var linkLocalAddress: InetAddress? = null

    /** the authenticated link (either direction) and its attempt; null = not logged in */
    private var live: LinkChannel? = null
    private var liveAttempt: Attempt? = null
    /** PC -> device sessions that are logging in now (main thread only) */
    private val reverseAttempts = mutableSetOf<Attempt>()
    /** since when the device has been without a link while trying (0 = not trying); see [listenerWanted] */
    private var tryingSinceMs = 0L
    private var searchSinceMs = 0L

    /**
     * One connection attempt, either direction. Its inputs are fixed when it starts; its login runs on the socket's
     * reader thread ([LinkLogin]); everything that changes the app's state is posted to the main thread.
     */
    private inner class Attempt(
        val gen: Int, val pc: FoundPc, val code: String?, val pin: PairedPc?, val trust: PinnedTrust,
        /** set for PC -> device: the session the PC opened to this device's listener */
        val reverse: ReverseSession? = null,
    ) {
        /** the plain socket of a device -> PC attempt, to know the device's own address of the link */
        val sockets = RecordingSocketFactory()
        var channel: LinkChannel? = null
        val login = LinkLogin(pin, code, Build.MODEL ?: "Android", listenerFp, { trust.seen })
        val localAddress: InetAddress? get() = reverse?.localAddress ?: sockets.last?.localAddress
    }

    /** OkHttp's WebSocket as a [LinkChannel]; an aborted login cancels instead of closing politely. */
    private class OkLink(val ws: WebSocket) : LinkChannel {
        override fun send(text: String): Boolean = ws.send(text)
        override fun close() { ws.close(1000, null) }
        fun abort() = ws.cancel()
    }

    /** Main thread: is this attempt still the one its events are about? */
    private fun current(a: Attempt): Boolean =
        if (a.reverse != null) a in reverseAttempts || a === liveAttempt else a.gen == generation

    /** One TLS client per connection: pinned to the paired PC's certificate, or recording it while pairing. */
    private fun clientFor(a: Attempt): OkHttpClient {
        val ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(a.trust), SecureRandom()) }
        return baseClient.newBuilder()
            .sslSocketFactory(ssl.socketFactory, a.trust)
            .hostnameVerifier { _, _ -> true }      // the certificate itself is pinned; its name does not matter
            .socketFactory(a.sockets)
            .build()
    }

    private fun connect(pc: FoundPc) {
        disconnectForward()
        target = pc
        val code = pendingCode
        val pin = if (code != null) null else pairingFor(pc, paired)
        if (code == null && pin == null) {
            link("connection not started: no pairing for target")
            phase = Phase.NeedsPairing(tr(R.string.pair_not_paired_with, pc.name))
            return
        }
        pinnedTo = pin
        phase = Phase.Connecting(pin?.name ?: pc.name)
        attemptStartedMs = SystemClock.elapsedRealtime()
        val url = "wss://${if (pc.host.contains(':') && !pc.host.startsWith("[")) "[${pc.host}]" else pc.host}:${pc.port}/ws"
        val req = try { Request.Builder().url(url).build() } catch (e: Exception) {
            link("connection not started: invalid target address")
            attemptStartedMs = 0L
            val why = tr(R.string.err_bad_address, LanAddress.format(pc.host, pc.port))
            if (code != null) { pendingCode = null; pendingTarget = null; pairOutcome = PairOutcome(false, why); phase = Phase.NeedsPairing(why) }
            else phase = Phase.Failed(why)
            return
        }
        link("connection opening direction=device_to_pc mode=${if (code != null) "code_pairing" else "token_login"}")
        val a = Attempt(++generation, pc, code, pin, PinnedTrust(pin?.fp, code != null))
        socket = clientFor(a).newWebSocket(req, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                link("WebSocket open; TLS accepted; HTTP=${response.code}")
            }
            override fun onMessage(webSocket: WebSocket, text: String) = loginStep(a, text)
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                link("WebSocket closing code=$code reason=${safeLinkReason(reason)}")
                webSocket.close(1000, null)
            }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                link("WebSocket closed code=$code reason=${safeLinkReason(reason)}")
                main.post { if (current(a)) linkDown(a, tr(R.string.err_closed_by_pc)) }
            }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                link("connection failed stage=TLS_or_WebSocket reason=${t.javaClass.simpleName} HTTP=${response?.code ?: "none"}")
                main.post {
                    if (!current(a)) return@post
                    val seen = a.trust.seen
                    if (a.pin != null && seen != null && seen != a.pin.fp) {
                        socket = null
                        attemptStartedMs = 0L
                        phase = Phase.NeedsPairing(tr(R.string.pair_identity_changed, a.pin.name))
                    } else {
                        if (a !== liveAttempt) noteLocalLinkFailure()
                        linkDown(a, failureText(t))
                    }
                }
            }
        })
        a.channel = OkLink(socket!!)
    }

    // ------------------------------------------------------------ PC -> device (the fallback)

    private val deviceListener = ReverseListener(ctx, ::admitReverse) { link(it) }
    private var listenerRequested = false

    private val listenerCheck = Runnable { updateListener() }
    private fun scheduleListenerCheck() {
        main.removeCallbacks(listenerCheck)
        main.postDelayed(listenerCheck, REVERSE_AFTER_MS + 100)
    }

    /** Main thread: open the listener when the device -> PC direction has had its chance; close it once linked. */
    private fun updateListener() {
        val want = listenerWanted(started, demo, live != null, paired.isNotEmpty(), pendingCode != null,
                                  tryingSinceMs, SystemClock.elapsedRealtime())
        if (want && !listenerRequested) {
            listenerRequested = true
            link("no link device -> PC yet: opening the listener for the PC")
            io.execute { deviceListener.start() }
        } else if (!want && listenerRequested) {
            closeListener()
        }
    }

    private fun closeListener() {
        if (!listenerRequested) return
        listenerRequested = false
        io.execute { deviceListener.stop() }
    }

    /** Session thread: the PC connected to the listener. Decided on the main thread; false = closed, nothing sent. */
    private fun admitReverse(session: ReverseSession): Boolean {
        val admitted = AtomicBoolean(false)
        val decided = CountDownLatch(1)
        main.post {
            try { admitted.set(acceptReverse(session)) } finally { decided.countDown() }
        }
        return decided.await(3, TimeUnit.SECONDS) && admitted.get()
    }

    private fun acceptReverse(session: ReverseSession): Boolean {
        if (!started || demo) return false
        val (pin, code) = when (val d = reverseAdmission(session.pcFp, paired, pendingCode, pendingTarget?.pcId, live != null)) {
            is Admission.Login -> d.pin to null
            is Admission.Pair -> null to d.code
            Admission.Reject -> return false
        }
        val host = session.peer.hostAddress ?: return false
        val trust = PinnedTrust(pin?.fp, code != null).also { it.seen = session.pcFp }
        val a = Attempt(generation, FoundPc(pin?.name ?: host, host, LanAddress.DEFAULT_PORT), code, pin, trust, session)
        a.channel = session
        reverseAttempts += a
        session.onMessage = { text -> loginStep(a, text) }
        session.onClosed = { main.post { reverseClosed(a) } }
        link("PC connected to this device (fallback) mode=${if (code != null) "code_pairing" else "token_login"}")
        return true
    }

    private fun reverseClosed(a: Attempt) {
        reverseAttempts.remove(a)
        if (a === liveAttempt) {
            link("fallback link closed")
            linkDown(a, tr(R.string.err_link_lost))
        }
    }

    // ------------------------------------------------------------ login (either direction)

    /** A failure in words of the interface language, never an exception's own (English) text. */
    private fun failureText(t: Throwable): String = tr(when (t) {
        is SocketTimeoutException, is ConnectException, is NoRouteToHostException, is UnknownHostException ->
            R.string.err_pc_unreachable
        is SSLException -> R.string.err_tls
        else -> R.string.err_link_lost
    })

    /**
     * On the socket's reader thread: one message through this attempt's [LinkLogin] (PBKDF2 must not run on the
     * main thread). Every decision that changes the app's state is posted to the main thread. Nothing is believed
     * before the login.
     */
    private fun loginStep(a: Attempt, text: String) {
        when (val step = a.login.step(text)) {
            is LoginStep.Send -> {
                val sent = a.channel?.send(step.text) == true
                link((if (step.text.contains("\"pair\"")) "code pairing proof" else "token login") + if (sent) " sent" else " send failed")
            }
            is LoginStep.Abort -> {
                link("login stopped: ${step.why}")
                (a.channel as? OkLink)?.abort() ?: a.channel?.close()
                if (step.badProof) main.post { if (current(a)) refused(a, tr(R.string.pair_no_proof)) }
            }
            is LoginStep.Paired -> {
                link("code pairing accepted; credentials verified")
                val address = if (a.reverse == null) LanAddress.format(a.pc.host, a.pc.port) else LanAddress.format(a.pc.host, LanAddress.DEFAULT_PORT)
                val pc = PairedPc(step.fp, step.server ?: a.pc.name, step.device, step.token, address, System.currentTimeMillis())
                main.post { if (current(a)) paired(pc) }
            }
            is LoginStep.LoggedIn -> {
                link("authenticated hello accepted protocol=${step.env.v ?: "missing"} direction=${if (a.reverse != null) "pc_to_device" else "device_to_pc"}")
                main.post { if (current(a)) loggedIn(a, step.env) else a.channel?.close() }
            }
            is LoginStep.Data -> main.post { if (a === liveAttempt) apply(step.env) }
            is LoginStep.Refused -> {
                link("PC refused the login reason=${safeLinkReason(step.error)}")
                a.channel?.close()
                // Another PC on the LAN without an open Pairing window may reach the listener first: that is not
                // the answer of the PC the person is pairing with, so it ends only that session.
                if (a.reverse != null && step.error == "pairing_closed") main.post { reverseAttempts.remove(a) }
                else main.post { if (current(a)) refused(a, refusalText(step.error, step.fp)) }
            }
            LoginStep.Ignore -> Unit
        }
    }

    /** Main thread: the PC's refusal in words; a pairing the PC no longer knows is dropped here too. */
    private fun refusalText(error: String?, fp: String?): String {
        if ((error == "not_paired" || error == "revoked") && fp != null) {
            paired = paired.filterNot { it.fp == fp }
            pairingStore.save(paired)
        }
        return tr(when (refusal(error)) {
            Refusal.REMOVED -> R.string.pair_removed
            Refusal.UNKNOWN_DEVICE -> R.string.pair_unknown_device
            Refusal.WRONG_CODE -> R.string.pair_wrong_code
            Refusal.CODE_EXPIRED -> R.string.pair_code_expired
            Refusal.PAIRING_CLOSED -> R.string.pair_closed
            Refusal.TOO_MANY -> R.string.pair_too_many_devices
            Refusal.OTHER -> R.string.err_refused
        })
    }

    /** Main thread: this attempt ended with a refusal that needs the person (a code, a choice on the PC). */
    private fun refused(a: Attempt, why: String) {
        disconnectAll()
        if (a.code != null) {
            pendingCode = null
            pendingTarget = null
            pairOutcome = PairOutcome(false, why)
        }
        phase = Phase.NeedsPairing(why)
        updateListener()
    }

    /** Main thread: the PC proved the code; the pairing is saved and the typed code is no longer needed. */
    private fun paired(pc: PairedPc) {
        paired = paired.filterNot { it.fp == pc.fp || it.address == pc.address } + pc
        pairingStore.save(paired)
        pinnedTo = pc
        pendingCode = null
        pendingTarget = null
        lastPairFailure = null
        codeDraft = ""
        addressDraft = ""
    }

    /**
     * Main thread: logged in (the PC's hello arrived). This link is now the one; the other direction is closed.
     * Remember this PC as the last one and keep its address current for the next start.
     */
    private fun loggedIn(a: Attempt, env: Envelope) {
        protocolVersion = env.v ?: 3
        controls = null
        telemetry = null
        if (a.reverse != null) {
            disconnectForward()               // a device -> PC attempt still running is not needed any more
            a.reverse.loggedIn()
            if (a.pin != null) pinnedTo = a.pin
        }
        reverseAttempts.filter { it !== a }.forEach { it.channel?.close() }
        reverseAttempts.clear()
        live = a.channel
        liveAttempt = a
        tryingSinceMs = 0L
        pcNotFound = false
        closeListener()
        linkLocalAddress = a.localAddress
        pinnedTo?.let { pin ->
            prefs.edit().putString("lastPc", pin.fp).apply()
            val address = LanAddress.format(a.pc.host, a.pc.port)
            if (a.reverse == null && pin.address != address) {
                paired = paired.map { if (it.fp == pin.fp) it.copy(address = address) else it }
                pairingStore.save(paired)
            }
        }
        apply(env)
        if (a.code != null) pairOutcome = PairOutcome(true, tr(R.string.pair_connected, serverName ?: "PC"))
    }

    /** Main thread: an attempt or the live link ended. */
    private fun linkDown(a: Attempt, why: String) {
        if (a === liveAttempt) {
            live = null
            liveAttempt = null
            pairOutcome = null                // "established" was about that link; the next press gets its own answer
            tryingSinceMs = SystemClock.elapsedRealtime()
            scheduleListenerCheck()
        }
        if (a.reverse == null) socket = null
        lost(why)
    }

    private fun lost(why: String) {
        link("link state changed to disconnected")
        attemptStartedMs = 0L
        if (live == null) linkLocalAddress = null
        if (pendingCode != null) lastPairFailure = why
        if (phase is Phase.NeedsPairing || live != null) return
        phase = Phase.Failed(why)
    }

    /** Closes the device -> PC attempt (and its link if that is the live one); PC -> device sessions stay. */
    private fun disconnectForward() {
        generation++
        socket?.let { link("closing local WebSocket"); it.close(1000, null) }
        socket = null
        attemptStartedMs = 0L
        if (liveAttempt?.reverse == null && liveAttempt != null) {
            live = null
            liveAttempt = null
            linkLocalAddress = null
        }
    }

    /** Closes every link and login in both directions (the listener itself is left to [updateListener]). */
    private fun disconnectAll() {
        disconnectForward()
        reverseAttempts.forEach { it.channel?.close() }
        reverseAttempts.clear()
        live?.close()
        live = null
        liveAttempt = null
        linkLocalAddress = null
    }

    private fun apply(env: Envelope) {
        lastMessageMs = System.currentTimeMillis()
        when (env.type) {
            "hello" -> {
                serverName = env.server ?: pinnedTo?.name ?: target?.name ?: "PC"
                firstModeAfterHello = true
                modeOperator = null
                modeTab = null
                clearLocalLinkFailures()
                phase = Phase.Connected(serverName ?: "PC")
                attemptStartedMs = 0L
            }
            "scan" -> {
                env.history?.let { history = it }
                env.scan?.let { scan = it }
            }
            "status" -> if (env.telemetry == kotlinx.serialization.json.JsonPrimitive("unauthenticated")) {
                telemetry = Telemetry(status = "unauthenticated")
            }
            "telemetry" -> env.telemetryFrame()?.let { frame ->
                navigation = navigation.telemetry(frame)
                receivedTelemetryMs = System.currentTimeMillis()
                telemetry = frame
                frame.channel?.let { activeChannel = it }
            }
            "channels" -> {
                env.available?.let { availableChannels = it }
                env.active?.let { activeChannel = it }
            }
            "controls" -> env.groups?.let { controls = ControlsCatalogue(env.allowed ?: false, it, env.actionmaps) }
            "command_result" -> when (commandNotice(env.ok ?: false, env.reason)) {
                null -> if (env.ok == true) lastResult = null
                CommandNotice.CONTROL_OFF -> refusedCommand(env.action, R.string.cmd_control_off)
                CommandNotice.GAME_NOT_IN_FRONT -> refusedCommand(env.action, R.string.cmd_game_not_in_front)
                CommandNotice.NO_KEY -> refusedCommand(env.action, R.string.cmd_no_key)
                CommandNotice.MOUSE_BINDING -> refusedCommand(env.action, R.string.cmd_mouse_binding)
                CommandNotice.UNSUPPORTED -> refusedCommand(env.action, R.string.cmd_unsupported)
                CommandNotice.WRONG_MODE -> refusedCommand(env.action, R.string.cmd_wrong_mode)
                CommandNotice.RATE_LIMITED -> refusedCommand(env.action, R.string.live_rate)
                CommandNotice.FILTERED -> refusedCommand(env.action, R.string.live_filtered)
                CommandNotice.MAP_INACTIVE -> refusedCommand(env.action, R.string.live_inactive)
                CommandNotice.HOLD_NOT_ALLOWED -> refusedCommand(env.action, R.string.live_hold)
                CommandNotice.UNKNOWN_ACTION -> refusedCommand(env.action, R.string.live_unknown)
                CommandNotice.FAILED -> refusedCommand(env.action, R.string.live_failed)
                CommandNotice.UNAUTHENTICATED -> refusedCommand(env.action, R.string.live_auth)
                CommandNotice.TRIGGER_ACTIONS_OFF -> refusedCommand(env.action, R.string.live_trigger_off)
            }
            "mode" -> {
                if (env.tab !in listOf("ship", "scanner", "body")) return
                if (freshRouteEdge(modeTab, env, firstModeAfterHello, modeOperator)) { routePrevious = modeTab; modeSeq += 1 }
                modeOperator = env.operatorMode
                modeTab = env.tab
                firstModeAfterHello = false
            }
        }
    }

    // ------------------------------------------------------------ device -> PC messages

    private var commandId = 0
    private var lastSentMs = 0L

    private fun refusedCommand(action: String?, notice: Int) =
        showCommandResult(CommandResult(action ?: "", false, tr(notice), System.currentTimeMillis()))

    /** Only refusals that need the person; transient, not a permanent warning occupying the controls screen. */
    private fun showCommandResult(result: CommandResult) {
        lastResult = result
        main.postDelayed({
            if (lastResult == result) lastResult = null
        }, 6_000L)
    }

    /** One tap = one command message. Taps closer than 150 ms are dropped here too (the PC drops them anyway). */
    fun send(action: String) = send(action, 0)

    fun send(action: String, holdMs: Long) {
        if (holdMs != 0L && controls?.groups?.flatMap { it.buttons }?.none {
                it.action == action && it.holdable == true && action in durationActions
            } != false) return
        val now = System.currentTimeMillis()
        if (now - lastSentMs < 150) return
        lastSentMs = now
        if (phase is Phase.Demo) return             // demo: the button simply does nothing
        val ws = live
        if (ws == null || phase !is Phase.Connected) {
            showCommandResult(CommandResult(action, false, tr(R.string.refuse_not_connected), now))
            return
        }
        commandId += 1
        ws.send(Outgoing.command(action, commandId, holdMs))
    }

    /** A paired PC applies and echoes this setting; it is intentionally separate from [send] game commands. */
    fun setChannel(channel: String) {
        if (phase is Phase.Demo || phase !is Phase.Connected || live == null) return
        if (channel != "auto" && channel !in availableChannels.mapNotNull { it.channel }) return
        live?.send(Outgoing.setChannel(channel))
    }

    // ------------------------------------------------------------ demo

    private var demoFeed: DemoFeed? = null

    var liveShot: String? = null
    /** Debug/screenshot override: major | minor; null keeps the normal cycling demo. */
    var demoCaution: String? = null

    private fun startDemo() {
        disconnectAll()
        closeListener()
        stopBrowse()
        stopDemo()
        phase = Phase.Demo
        val nowS = System.currentTimeMillis() / 1000.0
        val feed = DemoFeed(
            ctx,
            prefs.getString("demoManufacturer", "Drake") ?: "Drake",
            prefs.getString("demoShip", "Drake Cutlass Black") ?: "Drake Cutlass Black",
            demoCaution,
            demoPlayback,
            demoSeed,
            liveShot,
        )
        history = feed.initialScans.mapIndexed { i, s -> s.copy(time = nowS - 4.0 * i) }
        scan = history.firstOrNull()
        controls = feed.controls
        feed.onScan = { s ->
            scan = s
            history = (listOf(s) + history.filterNot { it.value == s.value && it.headline == s.headline }).take(12)
            lastMessageMs = System.currentTimeMillis()
        }
        feed.onTelemetry = { t -> navigation = navigation.telemetry(t); receivedTelemetryMs = System.currentTimeMillis(); telemetry = t; lastMessageMs = System.currentTimeMillis() }
        feed.start()
        demoFeed = feed
    }

    /** Leaving demo removes every sample value, so nothing of it is ever shown (or sent) as the PC's data. */
    private fun stopDemo() {
        val feed = demoFeed ?: return
        feed.stop()
        demoFeed = null
        scan = null
        history = emptyList()
        telemetry = null
        controls = null
        navigation = CockpitNavigation()
        modeTab = null
        lastResult = null
        lastMessageMs = 0L
    }
}
