package com.minitools.scsignature

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.security.SecureRandom
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext

/**
 * The app's real transport (OkHttp + PinnedTrust + Pairing + Outgoing) against the real PC server
 * (tools/pairing_test_server.py). Runs when SCSIG_PYTHON points at a Python with the PC requirements.
 */
class LinkSmokeTest {
    private val python = System.getenv("SCSIG_PYTHON")
    private val root = File(System.getProperty("scsig.shared") ?: "../../shared").parentFile

    private fun client(t: PinnedTrust): OkHttpClient {
        val ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(t), SecureRandom()) }
        return OkHttpClient.Builder().sslSocketFactory(ssl.socketFactory, t).hostnameVerifier { _, _ -> true }
            .readTimeout(5, TimeUnit.SECONDS).build()
    }

    private fun session(port: Int, t: PinnedTrust, onMsg: (WebSocket, Envelope) -> Unit): List<String> {
        val seen = LinkedBlockingQueue<String>()
        val ws = client(t).newWebSocket(Request.Builder().url("wss://127.0.0.1:$port/ws").build(), object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) {
                val env = Wire.decode(text)
                seen.add(if (env.type == "error") "error:${env.error}" else env.type)
                onMsg(webSocket, env)
            }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { seen.add("failure") }
        })
        val out = mutableListOf<String>()
        while (true) {
            val m = seen.poll(5, TimeUnit.SECONDS) ?: break
            out.add(m)
            if (m == "scan" || m.startsWith("error") || m == "failure") break
        }
        ws.cancel()
        return out
    }

    @Test
    fun pairThenLoginThenPinRefusesAnotherCertificate() {
        assumeTrue("set SCSIG_PYTHON to run against the PC server", python != null)
        val proc = ProcessBuilder(python, File(root, "tools/pairing_test_server.py").path, "40").redirectErrorStream(false).start()
        try {
            val (portS, fp) = proc.inputStream.bufferedReader().readLine().split(" ")
            val port = portS.toInt()
            var dev = ""; var tok = ""
            var st: Triple<String, String, ByteArray>? = null
            val pairT = PinnedTrust(null, true)
            val first = session(port, pairT) { ws, env ->
                when (env.type) {
                    "challenge" -> {
                        val dn = Pairing.randomHex(16)
                        val key = Pairing.key(Pairing.normalize("k7qm-4xrt")!!, env.nonce!!)
                        st = Triple(env.nonce!!, dn, key)
                        ws.send(Outgoing.pair(dn, "Pixel", Pairing.proof("device", key, pairT.seen!!, env.nonce!!, dn)))
                    }
                    "paired" -> {
                        val (sn, dn, key) = st!!
                        assertEquals(Pairing.proof("server", key, pairT.seen!!, sn, dn), env.proof)
                        dev = env.device!!; tok = env.token!!
                    }
                }
            }
            assertEquals(listOf("challenge", "paired", "hello", "scan"), first)
            assertEquals(fp, pairT.seen)
            val second = session(port, PinnedTrust(fp, false)) { ws, env ->
                if (env.type == "challenge") ws.send(Outgoing.login(dev, tok))
            }
            assertEquals(listOf("challenge", "hello", "scan"), second)
            // pinned to another certificate: the TLS handshake itself fails, nothing is sent
            val third = session(port, PinnedTrust("0".repeat(64), false)) { ws, env -> ws.send(Outgoing.login(dev, tok)) }
            assertTrue(third.toString(), third == listOf("failure"))
        } finally {
            proc.destroy()
        }
    }
}
