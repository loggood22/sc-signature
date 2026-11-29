import XCTest
@testable import SCSignature

final class MasterCautionModelTests: XCTestCase {
    func testNominalAndOffHaveNoFrame() {
        XCTAssertNil(MasterCautionModel.presentation(for: nil))
        XCTAssertNil(MasterCautionModel.presentation(for: ["prox": "NOMINAL", "misl": "OFF"]))
        XCTAssertNil(MasterCautionModel.presentation(for: ["shld": "MINOR_ON"]))
        XCTAssertNil(MasterCautionModel.presentation(for: ["shld": "MINOR_FLASHING"]))
        XCTAssertEqual(MasterCautionModel.presentation(for: ["shld": "MAJOR_ON"])?.annunciator, "shld")
    }

    func testProximityIsSolidWithCornersAndFlashes() {
        let p = MasterCautionModel.presentation(for: ["prox": "MINOR_FLASHING"])
        XCTAssertEqual(p?.severity, .minor)
        XCTAssertEqual(p?.annunciator, "prox")
        XCTAssertEqual(p?.striped, false)
        XCTAssertEqual(p?.flashes, true)
        XCTAssertEqual(p?.pattern, .solidCorners)
        XCTAssertEqual(p?.thicknessMillimeters, 5)
    }

    func testMissileIsFrequentZebraAndFlashes() {
        let p = MasterCautionModel.presentation(for: ["misl": "MAJOR_ON"])
        XCTAssertEqual(p?.severity, .major)
        XCTAssertEqual(p?.striped, true)
        XCTAssertEqual(p?.flashes, true)
        XCTAssertEqual(p?.pattern, .zebra)
        XCTAssertEqual(p?.thicknessMillimeters, 5)
        XCTAssertEqual(p?.labelPoints, 34)
    }

    func testMajorBeatsHigherPriorityMinor() {
        let p = MasterCautionModel.presentation(for: ["prox": "MINOR_ON", "misl": "MAJOR_FLASHING"])
        XCTAssertEqual(p?.severity, .major)
        XCTAssertEqual(p?.annunciator, "misl")
    }

    func testLabelPriorityIsProximityThenMissileAndIgnoresOthers() {
        let states = ["misl": "MAJOR_ON", "prox": "MAJOR_ON"]
        XCTAssertEqual(MasterCautionModel.presentation(for: states)?.annunciator, "prox")
        XCTAssertEqual(MasterCautionModel.presentation(for: ["hit": "MINOR_ON", "misl": "MINOR_ON"])?.annunciator, "misl")
    }

    func testColorsHaveRedDefaultAndAllRequestedChoices() {
        XCTAssertEqual(MasterCautionModel.palette(nil).main, 0xEA1F1A)
        XCTAssertEqual(MasterCautionModel.palette("yellow_black").main, 0xF2C14E)
        XCTAssertEqual(MasterCautionModel.palette("white").main, 0xF4F4F4)
        XCTAssertEqual(MasterCautionModel.palette("turquoise").main, 0x27D7D0)
        XCTAssertEqual(MasterCautionModel.palette("ship", shipAccent: 0x123ABC).main, 0x123ABC)
        XCTAssertEqual(MasterCautionModel.palette("red").stripe, 0x111820)
    }
}
