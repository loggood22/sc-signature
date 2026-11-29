package com.minitools.scsignature

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ConnectionDiagnosticsTest {
    @Test fun localAddressesAreRemovedFromExportText() {
        val text = sanitizeDiagnostic("connect 192.168.1.44:8765 then [fe80::a12:3%wlan0]:443")
        assertFalse(text.contains("192.168.1.44"))
        assertFalse(text.contains("fe80::"))
        assertTrue(text.count { it == '<' } == 2)
    }

    @Test fun usefulStagesRemainReadable() {
        assertTrue(sanitizeDiagnostic("network discovery start failed code=3; supervisor will retry")
            .contains("supervisor will retry"))
    }
}
