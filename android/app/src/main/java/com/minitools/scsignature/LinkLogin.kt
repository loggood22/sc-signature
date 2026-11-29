package com.minitools.scsignature

/**
 * The login on one link to the PC, whichever side opened the TCP connection (docs/PROTOCOL.md "Connection").
 *
 * Owner 25.11: one way for the person — find the PC, type the code it shows, "Connection established". The
 * direction is the apps' business: the device first connects to the PC; when nothing gets through (the PC's
 * firewall, a VPN) the device opens its listener (ReverseListener) and the PC connects to it. On either socket
 * the conversation is the same and so is this class: challenge -> hello (token) or pair (code proof) ->
 * paired (the PC's proof) -> hello. "Logged in" means the PC's own `hello` arrived on an authenticated link,
 * never that a code or a token was sent.
 *
 * Pure (no Android, no sockets): AppState carries out the steps; the unit tests play the PC.
 */

/** One socket to the PC, as the login and the app use it: OkHttp's WebSocket or a ReverseListener session. */
internal interface LinkChannel {
    fun send(text: String): Boolean
    fun close()
}

internal sealed interface LoginStep {
    /** send this to the PC */
    data class Send(val text: String) : LoginStep
    /** the PC proved the code: keep this pairing (pinned to [fp]) */
    data class Paired(val fp: String, val device: String, val token: String, val server: String?) : LoginStep
    /** the PC's own hello on an authenticated link: connected, really */
    data class LoggedIn(val env: Envelope) : LoginStep
    /** an ordinary message after the login */
    data class Data(val env: Envelope) : LoginStep
    /** the PC said no (or, for a closed pairing window, would say no): the reason for the person */
    data class Refused(val error: String?, val fp: String?) : LoginStep
    /** an untrusted PC, or a PC that could not prove the code: drop the socket */
    data class Abort(val why: String, val badProof: Boolean = false) : LoginStep
    data object Ignore : LoginStep
}

internal class LinkLogin(
    /** the saved pairing to log in with (the socket's certificate must be exactly its fp) */
    private val pin: PairedPc?,
    /** the code typed for this attempt (normalized), or null */
    private val code: String?,
    private val deviceName: String,
    /** this device's listener certificate, so the PC can pin it for the PC -> device fallback */
    private val listenerFp: String?,
    /** the PC certificate fingerprint of this socket (TLS server or client certificate) */
    private val peerFp: () -> String?,
    private val randomHex: (Int) -> String = Pairing::randomHex,
) {
    private class PairState(val serverNonce: String, val deviceNonce: String, val key: ByteArray, val fp: String)

    private var pairState: PairState? = null
    private var expectHello = false
    var loggedIn = false; private set

    fun step(text: String): LoginStep {
        val env = try { Wire.decode(text) } catch (e: Exception) { return LoginStep.Ignore }
        return when (env.type) {
            "challenge" -> challenge(env)
            "paired" -> {
                val st = pairState ?: return LoginStep.Abort("paired without a pairing")
                val device = env.device
                val token = env.token
                if (device == null || token == null || !device.matches(HEX16) || !token.matches(HEX64) ||
                    env.proof != Pairing.proof("server", st.key, st.fp, st.serverNonce, st.deviceNonce)) {
                    pairState = null
                    LoginStep.Abort("PC proof invalid", badProof = true)
                } else {
                    pairState = null
                    expectHello = true
                    LoginStep.Paired(st.fp, device, token, env.server)
                }
            }
            "error" -> LoginStep.Refused(env.error, peerFp())
            "hello" -> if (!expectHello || loggedIn) LoginStep.Ignore else {
                expectHello = false
                loggedIn = true
                LoginStep.LoggedIn(env)
            }
            else -> if (loggedIn) LoginStep.Data(env) else LoginStep.Ignore
        }
    }

    private fun challenge(env: Envelope): LoginStep {
        if (expectHello || pairState != null || loggedIn) return LoginStep.Ignore
        val nonce = env.nonce?.takeIf { it.matches(HEX32) } ?: return LoginStep.Abort("challenge without a nonce")
        val fp = peerFp() ?: return LoginStep.Abort("no PC certificate")
        if (pin != null && pin.fp == fp) {
            expectHello = true
            return LoginStep.Send(Outgoing.login(pin.device, pin.token, listenerFp))
        }
        if (code == null) return LoginStep.Abort("neither a saved pairing nor a code for this PC")
        // No code is open on that PC: say so instead of spending one of its tries.
        if (env.pairing == false) return LoginStep.Refused("pairing_closed", fp)
        val dn = randomHex(16)
        val key = Pairing.key(code, nonce)
        pairState = PairState(nonce, dn, key, fp)
        return LoginStep.Send(Outgoing.pair(dn, deviceName, Pairing.proof("device", key, fp, nonce, dn), listenerFp))
    }

    companion object {
        private val HEX16 = Regex("[0-9a-f]{16}")
        private val HEX32 = Regex("[0-9a-f]{32}")
        private val HEX64 = Regex("[0-9a-f]{64}")
    }
}

// ---------------------------------------------------------------- the path, decided without the person

/** How long the device -> PC direction has alone before the device also opens its listener for the PC. */
internal const val REVERSE_AFTER_MS = 4_000L

/** How long one "Pair" press may take, both directions included, before the person gets a reason. */
internal const val PAIR_SEARCH_MS = 20_000L

/**
 * Whether the device listener (PC -> device) should be open now. Tablet -> PC always goes first; the listener
 * opens only when that has not produced a link for [REVERSE_AFTER_MS], and only when there is something to log
 * in with (a code typed now, or a saved pairing). It closes as soon as a link is up.
 */
internal fun listenerWanted(
    started: Boolean, demo: Boolean, linkUp: Boolean, hasPairing: Boolean, pairingPending: Boolean,
    tryingSinceMs: Long, nowMs: Long,
): Boolean = started && !demo && !linkUp && (pairingPending || hasPairing) &&
    tryingSinceMs > 0L && nowMs - tryingSinceMs >= REVERSE_AFTER_MS

internal sealed interface Admission {
    data class Login(val pin: PairedPc) : Admission
    data class Pair(val code: String) : Admission
    data object Reject : Admission
}

/**
 * A PC connected to the device listener: may it log in, and with what? Without a typed code only the PC of a
 * saved pairing (its exact certificate); with a code, the PC the person chose (when its id is known).
 */
internal fun reverseAdmission(pcFp: String, paired: List<PairedPc>, code: String?, expectedPcId: String?,
                              linkUp: Boolean): Admission {
    if (linkUp) return Admission.Reject
    val pin = paired.firstOrNull { it.fp == pcFp }
    if (code != null && (expectedPcId.isNullOrEmpty() || pcFp.startsWith(expectedPcId))) return Admission.Pair(code)
    return pin?.let { Admission.Login(it) } ?: Admission.Reject
}

internal enum class PairTimeout { PC_NOT_FOUND, PC_NOT_ANSWERING }

/** After [PAIR_SEARCH_MS] without a link: either no PC was seen at all, or one was and neither direction worked. */
internal fun pairTimeout(foundPcs: Int, typedAddress: Boolean): PairTimeout =
    if (foundPcs == 0 && !typedAddress) PairTimeout.PC_NOT_FOUND else PairTimeout.PC_NOT_ANSWERING

/** The PC's refusal -> the words for the person (string ids live in AppState). */
internal enum class Refusal { WRONG_CODE, CODE_EXPIRED, PAIRING_CLOSED, REMOVED, UNKNOWN_DEVICE, TOO_MANY, OTHER }

internal fun refusal(error: String?): Refusal = when (error) {
    "bad_code" -> Refusal.WRONG_CODE
    "code_expired" -> Refusal.CODE_EXPIRED
    "pairing_closed" -> Refusal.PAIRING_CLOSED
    "revoked" -> Refusal.REMOVED
    "not_paired" -> Refusal.UNKNOWN_DEVICE
    "too_many_devices" -> Refusal.TOO_MANY
    else -> Refusal.OTHER
}

/** The answer to one "Pair" press: connected (the PC's data arrived) or the reason it did not happen. */
data class PairOutcome(val ok: Boolean, val text: String)
