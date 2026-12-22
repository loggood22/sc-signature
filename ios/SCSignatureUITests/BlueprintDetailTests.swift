import XCTest

/// Exercise the real lazy page, not just JSON decoding: 0.8.1 kept the data but
/// dropped ingredient/contract views after inserting the quality planner.
final class BlueprintDetailTests: XCTestCase {
    func testGreatswordKeepsEveryIngredientAndContract() throws {
        try checkDetail("10-Series Greatsword Cannon", contracts: 12)
    }

    func testAvesArmsKeepsEveryIngredientAndContract() throws {
        try checkDetail("Aves Arms", contracts: 7)
    }

    private func checkDetail(_ name: String, contracts: Int) throws {
        continueAfterFailure = false
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "blueprints", withExtension: "json"))
        let index = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        let blueprints = try XCTUnwrap(index["blueprints"] as? [[String: Any]])
        let bp = try XCTUnwrap(blueprints.first { $0["name"] as? String == name })
        let materials = try XCTUnwrap(bp["materials"] as? [[String: Any]])
        let groups = try XCTUnwrap(bp["missionGroups"] as? [[String: Any]])
        let missions = groups.flatMap { $0["missions"] as? [[String: Any]] ?? [] }
        XCTAssertEqual(materials.count, 3)
        XCTAssertEqual(missions.count, contracts)

        let app = XCUIApplication()
        app.launchArguments = ["-demoShot", "YES", "-tab", "blueprints", "-bpOpen", name, "-language", "en"]
        app.launch()
        defer { app.terminate() }
        XCTAssertTrue(app.staticTexts[name].waitForExistence(timeout: 15))

        // Only count text when it is actually laid out in the visible viewport.
        // Small drags retain overlap, including on phones and with tall contract cards.
        var expected: [String: [String]] = [:]
        for (i, material) in materials.enumerated() {
            let name = try XCTUnwrap(material["name"] as? String)
            let quantity = try XCTUnwrap(material["quantity"] as? NSNumber)
            let unit = try XCTUnwrap(material["unit"] as? String)
            expected["bp.ingredient.\(i)"] = [name, "\(quantity.stringValue) \(unit)"]
        }
        for (g, group) in groups.enumerated() {
            expected["bp.giver.\(g)"] = [try XCTUnwrap(group["giver"] as? String)]
            for (i, mission) in (group["missions"] as? [[String: Any]] ?? []).enumerated() {
                expected["bp.mission.\(g).\(i)"] = [try XCTUnwrap(mission["name"] as? String)]
            }
        }
        for _ in 0..<50 {
            for (id, labels) in expected {
                let element = id.hasPrefix("bp.ingredient.") ? app.buttons[id] : app.staticTexts[id]
                if element.isHittable && !element.frame.isEmpty {
                    for label in labels { XCTAssertTrue(element.label.contains(label), "\(id): \(element.label)") }
                    expected.removeValue(forKey: id)
                }
            }
            if expected.isEmpty { break }
            // The outside padding avoids dragging one of the full-width quality sliders.
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.99, dy: 0.8))
                .press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.99, dy: 0.55)))
        }
        XCTAssertTrue(expected.isEmpty, "Missing visible recipe rows: \(expected.keys.sorted())")
    }
}

final class LiveDashboardTests: XCTestCase {
    private func launch(_ scene: String, tab: String) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-demoShot", "YES", "-tab", tab, "-liveShot", scene,
                               "-language", "en", "-showActivity", "YES"]
        app.launch()
        addTeardownBlock { app.terminate() }
        return app
    }

    func testMissionClockListAndReward() {
        let app = launch("mission", tab: "body")
        XCTAssertTrue(app.staticTexts["Deliver to Port Tressler"].waitForExistence(timeout: 15))
        XCTAssertTrue(app.staticTexts["42:00"].exists)
        XCTAssertTrue(app.staticTexts["1/3"].exists)
        XCTAssertTrue(app.staticTexts["Reach the beacon"].exists)
        let reward = app.buttons["mission.blueprint.87e05846-69fd-4328-a809-5fd78c31c86c"]
        XCTAssertTrue(reward.exists)
        for _ in 0..<3 where !reward.isHittable { app.swipeUp() }
        reward.tap()
        XCTAssertTrue(app.staticTexts["Aves Arms"].waitForExistence(timeout: 15))
    }

    func testActivityAndShopResult() {
        let app = launch("activity", tab: "body")
        let shop = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "100 aUEC · Success"))
        XCTAssertTrue(shop.firstMatch.waitForExistence(timeout: 15))
    }

    func testPerformanceSheet() {
        let app = launch("performance", tab: "ship")
        XCTAssertTrue(app.staticTexts["VRAM used"].waitForExistence(timeout: 15))
        XCTAssertTrue(app.staticTexts["Server FPS"].exists)
        app.buttons["Close"].tap()
        XCTAssertTrue(app.staticTexts["Server FPS"].waitForNonExistence(timeout: 5))
    }
}
