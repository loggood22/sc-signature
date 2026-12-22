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

    @Test fun v2AndV3AreAdditive() {
        for (v in listOf(2, 3, 4)) assertEquals(v, Wire.decode("""{"type":"hello","v":$v}""").v)
        assertNull(Wire.decode("""{"type":"telemetry","telemetry":{"frames":{}}}""").telemetryFrame()?.frames?.game)
        val status = Wire.decode("""{"type":"status","telemetry":"unauthenticated"}""")
        assertEquals(kotlinx.serialization.json.JsonPrimitive("unauthenticated"), status.telemetry)
        assertNull(status.telemetryFrame())
        assertEquals("FLIGHT", Wire.decode(File(protocol, "mode.json").readText()).operatorMode)
        val game = Wire.decode(File(protocol, "telemetry.json").readText()).telemetryFrame()?.frames?.game
        assertEquals("IN_GAME", game?.phase)
        assertEquals(42.0, game?.debug?.network?.pingMs)
    }

    @Test fun v4ControlsUseOnlyFourDurationActions() {
        val controls = Wire.decode(File(protocol, "controls.json").readText()).groups!!
        val buttons = controls.flatMap { it.buttons }
        assertEquals(142, buttons.size)
        assertEquals(durationActions, buttons.filter { it.holdable == true }.map { it.action }.toSet())
        assertEquals(34, controls.first { it.name == "Emotes" }.buttons.size)
        assertFalse(Outgoing.command("v_ifcs_core_toggle", 1).contains("hold_ms"))
        assertTrue(Outgoing.command("v_scanning_trigger_scan", 2, 450).contains("\"hold_ms\":450"))
    }

    @Test fun missionClockAndDemos() {
        val sample = Wire.decode(File(protocol, "telemetry.json").readText()).telemetryFrame()!!
        assertEquals(1795000002000, sample.gameTime(12000, 10000))
        assertEquals(12000L, Telemetry().gameTime(12000, 10000))
        assertEquals(2L, sample.frames!!.actor!!.state!!.missions!!.single().revision)
        val demo = DemoTourGenerator()
        assertEquals(3, demo.stillTelemetry("mission").frames!!.actor!!.state!!.missions!!.size)
        assertEquals(2, demo.stillTelemetry("activity").frames!!.activity!!.size)
        assertEquals(8120L, demo.stillTelemetry("performance").frames!!.game!!.debug!!.vram!!.usedMb)
        for (mode in listOf("mining", "salvage", "turret")) {
            assertEquals(mode.uppercase(), demo.stillTelemetry(mode).frames!!.actor!!.state!!.operatorMode)
        }
    }
}
