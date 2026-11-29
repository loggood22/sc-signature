package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.KeyPairGenerator
import java.util.Date

class LocalTlsIdentityTest {
    @Test fun generatedCertificateMatchesItsPrivateKeyAndIsCurrentlyValid() {
        val pair = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
        val cert = LocalTlsIdentity.selfSignedCertificate(pair, "SC Signature test")
        cert.checkValidity(Date())
        cert.verify(pair.public)
        assertEquals("RSA", cert.publicKey.algorithm)
        assertTrue(cert.subjectX500Principal.name.contains("SC Signature test"))
    }
}
