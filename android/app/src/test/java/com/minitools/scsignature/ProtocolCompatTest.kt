package com.minitools.scsignature

import org.junit.Assert.*
import org.junit.Test
import java.io.File

class ProtocolCompatTest {
    private val protocol = File(System.getProperty("scsig.shared") ?: "../../shared", "protocol")

    @Test fun everyPublicSampleDecodes() {
        val files = protocol.listFiles { f -> f.name.endsWith(".json") }!!.sortedBy { it.name }
        assertTrue(files.size >= 10)
        files.forEach { file -> assertTrue(file.name, Wire.decode(file.readText()).type.isNotEmpty()) }
    }

    @Test fun syntheticTelemetryAndAmbiguousScanDecode() {
        val telemetry = Wire.decode(File(protocol, "telemetry.json").readText()).telemetryFrame()!!
        assertEquals("synthetic", telemetry.source)
        assertEquals("DRAK_Cutlass_Black_100000001", telemetry.vehicle!!.className)
        val scan = Wire.decode(File(protocol, "scan.json").readText()).scan!!
        assertEquals(19200, scan.value)
        assertEquals(setOf("Savrilium", "Aslarite"), scan.candidates.map { it.name }.toSet())
        assertEquals("ship rock", scanCategoryLabel("ship", "ship rock"))
        assertEquals("ship", scanCategoryLabel("ship", null))
    }

    @Test fun englishIsTheDefaultLanguage() {
        assertEquals(Lang.EN, Lang.pick("auto", Lang.RU))
        assertEquals(listOf(Lang.EN, Lang.RU), Lang.choices)
    }
}
