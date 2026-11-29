package com.minitools.scsignature

import android.content.Context
import java.io.File
import java.math.BigInteger
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.SecureRandom
import java.security.Signature
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * A per-installation TLS identity stored only in this app's private, no-backup sandbox.
 *
 * AndroidKeyStore keys cannot be used for TLS server authentication on several vendor builds:
 * Conscrypt asks the provider for a raw RSA/ECDSA operation which those hardware keystores reject.
 * A software key in an app-private PKCS#12 file avoids that vendor-specific failure while keeping
 * the same TLS certificate pinning (the PC pins this certificate for the PC -> device fallback). The key is never transmitted.
 */
internal object LocalTlsIdentity {
    private const val FILE_NAME = "scsig-device-tls-v5.p12"
    private const val PREFS = "scsig_tls_identity"
    private const val PASSWORD = "password_v5"

    /** The identity and the password its key is stored under (the key manager needs both). */
    @Synchronized
    fun loadWithPassword(ctx: Context, alias: String): Pair<KeyStore, CharArray> {
        val store = load(ctx, alias)
        val prefs = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        return store to (prefs.getString(PASSWORD, null) ?: error("TLS identity password missing")).toCharArray()
    }

    @Synchronized
    fun load(ctx: Context, alias: String): KeyStore {
        val prefs = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val passwordText = prefs.getString(PASSWORD, null) ?: Pairing.randomHex(32).also {
            prefs.edit().putString(PASSWORD, it).commit()
        }
        val password = passwordText.toCharArray()
        val file = File(ctx.noBackupFilesDir, FILE_NAME)
        if (file.isFile) {
            runCatching {
                return KeyStore.getInstance("PKCS12").apply { file.inputStream().use { load(it, password) } }
            }
        }

        val pair = KeyPairGenerator.getInstance("RSA").apply { initialize(2048, SecureRandom()) }.generateKeyPair()
        val certificate = selfSignedCertificate(pair, "SC Signature Android")
        val store = KeyStore.getInstance("PKCS12").apply {
            load(null, password)
            setKeyEntry(alias, pair.private, password, arrayOf(certificate))
        }
        val tmp = File(ctx.noBackupFilesDir, "$FILE_NAME.tmp")
        tmp.outputStream().use { store.store(it, password) }
        if (!tmp.renameTo(file)) {
            file.delete()
            check(tmp.renameTo(file)) { "cannot persist TLS identity" }
        }
        return store
    }

    internal fun selfSignedCertificate(pair: KeyPair, commonName: String): X509Certificate {
        val now = System.currentTimeMillis()
        val algorithm = sequence(oid(1, 2, 840, 113549, 1, 1, 11), der(0x05, byteArrayOf()))
        val name = sequence(set(sequence(oid(2, 5, 4, 3), der(0x0c, commonName.toByteArray(Charsets.UTF_8)))))
        val validity = sequence(utcTime(Date(now - 86_400_000L)), utcTime(Date(now + 20L * 365 * 86_400_000L)))
        val serial = BigInteger(128, SecureRandom()).abs().max(BigInteger.ONE)
        val tbs = sequence(
            der(0xa0, integer(BigInteger.valueOf(2))), // X.509 v3
            integer(serial), algorithm, name, validity, name, pair.public.encoded,
        )
        val signer = Signature.getInstance("SHA256withRSA").apply { initSign(pair.private); update(tbs) }
        val encoded = sequence(tbs, algorithm, der(0x03, byteArrayOf(0) + signer.sign()))
        return (CertificateFactory.getInstance("X.509").generateCertificate(encoded.inputStream()) as X509Certificate).also {
            it.verify(pair.public)
        }
    }

    private fun utcTime(date: Date): ByteArray {
        val f = SimpleDateFormat("yyMMddHHmmss'Z'", Locale.ENGLISH).apply { timeZone = TimeZone.getTimeZone("UTC") }
        return der(0x17, f.format(date).toByteArray(Charsets.UTF_8))
    }

    private fun integer(value: BigInteger): ByteArray = der(0x02, value.toByteArray())
    private fun sequence(vararg parts: ByteArray): ByteArray = der(0x30, parts.fold(byteArrayOf()) { a, b -> a + b })
    private fun set(vararg parts: ByteArray): ByteArray = der(0x31, parts.fold(byteArrayOf()) { a, b -> a + b })

    private fun oid(vararg arcs: Int): ByteArray {
        require(arcs.size >= 2 && arcs[0] in 0..2 && arcs[1] >= 0)
        val out = ArrayList<Byte>()
        out += (arcs[0] * 40 + arcs[1]).toByte()
        for (arc in arcs.drop(2)) {
            require(arc >= 0)
            val encoded = ArrayList<Byte>()
            var n = arc
            encoded += (n and 0x7f).toByte()
            n = n ushr 7
            while (n > 0) { encoded += ((n and 0x7f) or 0x80).toByte(); n = n ushr 7 }
            out.addAll(encoded.reversed())
        }
        return der(0x06, out.toByteArray())
    }

    private fun der(tag: Int, content: ByteArray): ByteArray {
        val length = when {
            content.size < 128 -> byteArrayOf(content.size.toByte())
            content.size <= 0xff -> byteArrayOf(0x81.toByte(), content.size.toByte())
            else -> byteArrayOf(0x82.toByte(), (content.size ushr 8).toByte(), content.size.toByte())
        }
        return byteArrayOf(tag.toByte()) + length + content
    }
}
