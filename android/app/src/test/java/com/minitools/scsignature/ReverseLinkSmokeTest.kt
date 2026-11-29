package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.net.InetAddress
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.util.Collections
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * PC -> device end to end: the app's real listener (DeviceLinkServer, WebSocket frames, TLS with a client
 * certificate) and its real login (LinkLogin) against the real PC connector (tools/reverse_test_pc.py). Runs when
 * SCSIG_PYTHON points at a Python with the PC requirements.
 */
class ReverseLinkSmokeTest {
    private val python = System.getenv("SCSIG_PYTHON")
    private val root = File(System.getProperty("scsig.shared") ?: "../../shared").parentFile

    private fun identity(): Pair<KeyStore, CharArray> {
        val pair = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
        val cert = LocalTlsIdentity.selfSignedCertificate(pair, "SC Signature test device")
        val password = "test".toCharArray()
        return KeyStore.getInstance("PKCS12").apply {
            load(null, password)
            setKeyEntry("device", pair.private, password, arrayOf(cert))
        } to password
    }

    private class Run(val steps: List<LoginStep>, val pcOutput: String)

    private fun run(typed: String, pcCode: String): Run {
        val (ks, password) = identity()
        val steps = Collections.synchronizedList(mutableListOf<LoginStep>())
        val finished = CountDownLatch(1)
        val server = DeviceLinkServer(ks, password, InetAddress.getByName("127.0.0.1"), { session ->
            val login = LinkLogin(null, Pairing.normalize(typed), "Pixel 9", "cd".repeat(32), { session.pcFp })
            session.onMessage = { text ->
                val step = login.step(text)
                steps += step
                when (step) {
                    is LoginStep.Send -> session.send(step.text)
                    is LoginStep.Data, is LoginStep.Refused, is LoginStep.Abort -> finished.countDown()
                    else -> Unit
                }
            }
            session.onClosed = { finished.countDown() }
            true
        })
        server.start()
        val proc = ProcessBuilder(python, File(root, "tools/reverse_test_pc.py").path, server.port.toString(), pcCode, "8")
            .redirectErrorStream(true).start()
        try {
            finished.await(15, TimeUnit.SECONDS)
            val out = proc.inputStream.bufferedReader().readText()
            proc.waitFor(15, TimeUnit.SECONDS)
            return Run(steps.toList(), out)
        } finally {
            proc.destroy()
            server.stop()
        }
    }

    @Test
    fun thePcComesToTheDeviceAndPairsWithTheCodeShownOnThePc() {
        assumeTrue("set SCSIG_PYTHON to run against the PC connector", python != null)
        val ok = run(typed = "k7qm-4xrt", pcCode = "K7QM4XRT")
        val kinds = ok.steps.map { it::class.simpleName }
        assertEquals(kinds.toString(), listOf("Send", "Paired", "LoggedIn"), kinds.take(3))
        assertTrue(ok.steps.drop(3).any { it is LoginStep.Data && it.env.type == "scan" })
        assertTrue(ok.pcOutput, ok.pcOutput.contains("devices 1 listener_pinned 1"))

        val wrong = run(typed = "AAAA-BBBB", pcCode = "K7QM4XRT")
        assertFalse(wrong.steps.toString(), wrong.steps.any { it is LoginStep.LoggedIn || it is LoginStep.Paired })
        assertTrue(wrong.steps.toString(), wrong.steps.any { it is LoginStep.Refused && it.error == "bad_code" })
        assertTrue(wrong.pcOutput, wrong.pcOutput.contains("devices 0"))
    }
}
