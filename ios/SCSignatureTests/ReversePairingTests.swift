import XCTest
@testable import SCSignature

final class ReversePairingTests: XCTestCase {
    func testReverseComparisonMatchesPCAndAndroid() {
        let pc = String(repeating: "11", count: 32)
        let device = String(repeating: "22", count: 32)
        let nonce = String(repeating: "33", count: 16)
        let code = Pairing.comparisonCode(pcFP: pc, deviceFP: device, nonce: nonce)
        XCTAssertEqual(code, "446134")
        let key = Pairing.reverseKey(code: code!, nonce: nonce)!
        XCTAssertEqual(Pairing.hex(key), "367f6a5b59e0de5e35f559c88ebaee2fb00c1d2785b902b4f2aeda6a8afd17ef")
        XCTAssertEqual(Pairing.reverseProof("pc", key: key, pcFP: pc, deviceFP: device, nonce: nonce),
                       "f78d79f560314243cece4131675fd8f9125ef4741042349fced4742245669043")
        XCTAssertEqual(Pairing.reverseProof("device", key: key, pcFP: pc, deviceFP: device, nonce: nonce),
                       "a2a88ce12985b3dca2010bc4541fe633d49886beb7353ad8d08d07da922b86f4")
    }
}
