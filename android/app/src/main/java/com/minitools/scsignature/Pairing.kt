package com.minitools.scsignature

import android.content.Context
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.crypto.Mac
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec
import javax.crypto.spec.SecretKeySpec
import javax.net.ssl.X509TrustManager

/**
 * Pairing with a PC (docs/PROTOCOL.md "Connection"; the PC side is sc_signature/pairing.py).
 * The same numbers as shared/pairing_vectors.json (checked in PairingTest).
 */
object Pairing {
    const val ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    const val ITERATIONS = 100_000
    const val SALT_PREFIX = "scsig-pair-v2:"
    private val random = SecureRandom()

    /** What the person typed -> the 8 code symbols, or null. */
    fun normalize(typed: String): String? {
        val s = typed.uppercase().filter { it !in " -_\t" }.replace('O', '0').replace('I', '1').replace('L', '1')
        return if (s.length == 8 && s.all { it in ALPHABET }) s else null
    }

    fun hex(b: ByteArray): String = b.joinToString("") { "%02x".format(it) }

    fun sha256Hex(b: ByteArray): String = hex(MessageDigest.getInstance("SHA-256").digest(b))

    fun randomHex(bytes: Int): String = ByteArray(bytes).also { random.nextBytes(it) }.let(::hex)

    fun key(code: String, serverNonce: String): ByteArray {
        val spec = PBEKeySpec(code.toCharArray(), (SALT_PREFIX + serverNonce).toByteArray(Charsets.UTF_8), ITERATIONS, 256)
        return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).encoded
    }

    fun proof(role: String, key: ByteArray, fp: String, serverNonce: String, deviceNonce: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(key, "HmacSHA256"))
        return hex(mac.doFinal("$role:$fp:$serverNonce:$deviceNonce".toByteArray(Charsets.UTF_8)))
    }
}

/** One PC this device is paired with: the certificate it is pinned to and the token it logs in with. */
@Serializable
data class PairedPc(
    val fp: String,
    val name: String,
    val device: String,
    val token: String,
    val address: String? = null,
    val pairedMs: Long = 0,
)

/** Pairings in the app's private storage (no cloud backup: android:allowBackup="false"). */
class PairingStore(ctx: Context) {
    private val prefs = ctx.getSharedPreferences("scsig_pairing", Context.MODE_PRIVATE)
    private val ser = ListSerializer(PairedPc.serializer())

    fun load(): List<PairedPc> = try {
        prefs.getString("pcs", null)?.let { Wire.json.decodeFromString(ser, it) } ?: emptyList()
    } catch (e: Exception) {
        emptyList()
    }

    fun save(list: List<PairedPc>) {
        prefs.edit().putString("pcs", Wire.json.encodeToString(ser, list)).apply()
    }
}

/**
 * TLS check for one connection. With a pinned fingerprint: only that certificate is accepted (anything else
 * fails the handshake). While pairing (the person typed a code): any certificate is accepted and recorded;
 * the pairing proof then binds the code to exactly that certificate, so another machine cannot use it.
 * Without either, no connection is made at all.
 */
class PinnedTrust(private val pinned: String?, private val pairing: Boolean) : X509TrustManager {
    @Volatile var seen: String? = null

    override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
        if (chain.isEmpty()) throw CertificateException("no certificate")
        val fp = Pairing.sha256Hex(chain[0].encoded)
        seen = fp
        if (pinned != null && fp != pinned) throw CertificateException("not the paired PC")
        if (pinned == null && !pairing) throw CertificateException("not paired")
    }

    override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) {
        throw CertificateException("no client certificates")
    }

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}
