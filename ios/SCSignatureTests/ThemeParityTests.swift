import XCTest
@testable import SCSignature

final class ThemeParityTests: XCTestCase {
    /// Values below were worked out independently from Android Theme.kt (not copied
    /// from the iOS implementation): frame ink -> maker, then grey(base) using
    /// .2126/.7152/.0722 and lerp(grey, maker, .035/.075/.11).  Flight text/dim
    /// and the safety colours are constants.  Keeping the full row printed makes a
    /// tablet-side parity failure immediately comparable with Kotlin's toArgb().
    func testFlightPaletteMatchesKotlinFormulaForFourMakers() throws {
        let expected: [String: [UInt32]] = [
            "anvil":   [0xC09C6D, 0xC09C6D, 0x171614, 0x25221F, 0x34302B, 0xC09C6D, 0x5E4E3A, 0xF2F5F7, 0x96A3AE, 0x59E1AD, 0xF4BB43, 0xEA3E3A],
            "drake":   [0xE5CA4E, 0xE5CA4E, 0x191813, 0x28261D, 0x383528, 0xE5CA4E, 0x6E632C, 0xF2F5F7, 0x96A3AE, 0x59E1AD, 0xF4BB43, 0xEA3E3A],
            "aegis":   [0x7FB6E0, 0x7FB6E0, 0x151718, 0x202427, 0x2D3338, 0x7FB6E0, 0x415A6C, 0xF2F5F7, 0x96A3AE, 0x59E1AD, 0xF4BB43, 0xEA3E3A],
            "default": [0xA9C7E3, 0xA9C7E3, 0x07131C, 0x0B1B28, 0x122635, 0x8DDCF5, 0x3D718A, 0xF2F5F7, 0x96A3AE, 0x59E1AD, 0xF4BB43, 0xEA3E3A],
        ]
        for (id, row) in expected {
            let p = try XCTUnwrap(Theme.palette(for: id, style: .flight))
            let got = [p.frameInk, p.manufacturerAccent, p.hudBg, p.hudPanel, p.hudPanelRaised, p.hudAccent, p.hudLine, p.hudText, p.hudDim, p.hudSafe, p.hudCaution, p.hudAlert].map(\.hex)
            print("\\(id): " + got.map { String(format: "%06X", $0) }.joined(separator: " "))
            XCTAssertEqual(got, row, "Kotlin palette mismatch for \\(id)")
        }
    }
}

final class LiveTelemetryTests: XCTestCase {
    func testOneRoutePerOperatorChange() throws {
        var nav = FlightNavigation()
        for op in ["FLIGHT", "SCANNING", "MINING", "SALVAGE", "TURRET", "MISSILE",
                   "QUANTUM_NAVIGATION", "REFUEL", "COMBAT", "FLIGHT"] {
            let tab = op == "SCANNING" ? "scanner" : "ship"
            let json = #"{"type":"mode","tab":"\#(tab)","operator":"\#(op)","route_edge":true}"#
            var event = try Wire.decoder.decode(Envelope.self, from: Data(json.utf8))
            XCTAssertEqual(nav.updateMode(event), tab)
            XCTAssertEqual(nav.shipPage, ["TURRET", "MISSILE"].contains(op) ? "weapons" : "overview")
            XCTAssertNil(nav.updateMode(event)) // manual choice holds
            event.routeEdge = false
            var replay = FlightNavigation()
            XCTAssertNil(replay.updateMode(event))
        }
        XCTAssertFalse(FlightNavigation.follows("scanner", previous: "ship", auto: false))
        XCTAssertTrue(FlightNavigation.follows("body", previous: "ship", auto: false))
    }

    func testSparseLiveAndV2() throws {
        for v in [2, 3, 4] {
            let data = Data(#"{"type":"hello","v":\#(v)}"#.utf8)
            XCTAssertEqual(try Wire.decoder.decode(Envelope.self, from: data).type, "hello")
        }
        let data = Data(#"{"type":"telemetry","telemetry":{"frames":{}}}"#.utf8)
        guard case .frame(let old) = try Wire.decoder.decode(Envelope.self, from: data).telemetry else {
            return XCTFail("Missing frame")
        }
        XCTAssertNil(old.frames?.game)
        let status = Data(#"{"type":"status","telemetry":"unauthenticated"}"#.utf8)
        guard case .status("unauthenticated") = try Wire.decoder.decode(Envelope.self, from: status).telemetry else {
            return XCTFail("Missing telemetry status")
        }
        let demo = DemoTourGenerator()
        let foot = demo.stillTelemetry(scene: "foot")
        XCTAssertNil(foot.frames?.actor?.state?.trackedContract)
        XCTAssertEqual(foot.frames?.actor?.state?.location?.hierarchy?.last?.displayName, "New Babbage")
        XCTAssertNil(foot.frames?.game?.debug)
        XCTAssertEqual(demo.stillTelemetry(scene: "game").frames?.game?.debug?.network?.pingMs, 42)
        XCTAssertEqual(demo.stillTelemetry(scene: "menu").frames?.game?.phase, "MENU")
        XCTAssertEqual(demo.stillTelemetry(scene: "auth").status, "unauthenticated")
        XCTAssertEqual(QuantumTravel(state: "IDLE", spoolRatio: 0.4).phase, "SPOOLING")
        XCTAssertEqual(QuantumTravel(state: "ALIGNING", spoolRatio: 0.4).phase, "ALIGNING")
    }

    func testMissionsAndDebug() throws {
        let demo = DemoTourGenerator()
        let frame = demo.stillTelemetry(scene: "mission")
        let received = Date(timeIntervalSince1970: 10)
        XCTAssertEqual(frame.gameDate(at: received.addingTimeInterval(2), received: received).timeIntervalSince1970,
                       1795000002, accuracy: 0.001)
        XCTAssertEqual(Telemetry().gameDate(at: received, received: nil), received)
        XCTAssertEqual(frame.frames?.actor?.state?.missions?.count, 3)
        XCTAssertEqual(demo.stillTelemetry(scene: "activity").frames?.activity?.count, 2)
        XCTAssertEqual(demo.stillTelemetry(scene: "performance").frames?.game?.debug?.vram?.usedMb, 8120)
        for mode in ["mining", "salvage", "turret"] {
            XCTAssertEqual(demo.stillTelemetry(scene: mode).frames?.actor?.state?.operatorMode, mode.uppercased())
        }
        XCTAssertEqual(durationActions.count, 4)
        XCTAssertFalse(durationActions.contains("v_ifcs_core_toggle"))
    }
}
