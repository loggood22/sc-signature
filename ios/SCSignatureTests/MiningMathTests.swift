import XCTest
@testable import SCSignature

final class MiningMathTests: XCTestCase {
    func testSharedPythonVectorsMatchMobileFormula() throws {
        let source = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let url = source.appendingPathComponent("shared/scmdb/live/mining_solver_vectors.json")
        let root = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
        for raw in root["cases"] as! [[String: Any]] {
            let answer = miningAnswer(power: raw["power"] as! Double, resistanceFactor: raw["resistanceFactor"] as! Double,
                                      mass: raw["mass"] as? Double, resistancePct: raw["resistancePct"] as? Double)
            XCTAssertEqual(answer.possible, raw["possible"] as? Bool)
            XCTAssertEqual(answer.powerNeeded!, raw["powerNeeded"] as! Double, accuracy: 0.01)
            XCTAssertEqual(answer.effectiveResistancePct!, raw["effectiveResistancePct"] as! Double, accuracy: 0.01)
        }
    }
}
