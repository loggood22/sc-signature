import XCTest
@testable import SCSignature

/// The shipped SCMDB index and the shared formatting rules; tests/test_blueprints.py (PC) and
/// BlueprintIndexTest.kt (Android) hold the same expectations on the same file.
final class BlueprintIndexTests: XCTestCase {
    private static let index: BpIndex = {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        return try! BpIndex.parse(Data(contentsOf: root.appendingPathComponent("shared/scmdb/ptu/blueprints.json")))
    }()
    private var index: BpIndex { Self.index }
    private var cannon: BpBlueprint { index.blueprints.first { $0.name == "10-Series Greatsword Cannon" }! }

    func testIngredientsCarryUnits() {
        XCTAssertEqual(cannon.materials.map(BpFormat.quantity), ["0.64 SCU", "0.09 SCU", "0.32 SCU"])
        XCTAssertTrue(cannon.materials.allSatisfy(\.mineable))
        let gem = index.blueprints.flatMap(\.materials).first { $0.unit == "pcs" }!
        XCTAssertTrue(BpFormat.quantity(gem).hasSuffix(" pcs"))
    }

    func testMissionsAreGroupedByGiver() {
        let group = cannon.missionGroups[0]
        XCTAssertEqual(group.giver, "Headhunters")
        let reps = group.missions.map { $0.minimumReputation ?? 0 }
        XCTAssertEqual(reps, reps.sorted())
        XCTAssertTrue(group.missions.allSatisfy { !$0.systems.isEmpty })
    }

    func testPlacesAreOrderedByBestYieldAndHintAtOtherIngredients() {
        let iron = index.ore("Iron")!.places
        XCTAssertTrue(zip(iron, iron.dropFirst()).allSatisfy { ($0.bestMax ?? 0) >= ($1.bestMax ?? 0) })
        XCTAssertEqual(iron.first?.location, "Pyro V-c (Adir)")
        XCTAssertEqual(index.alsoHere(cannon, ore: "Iron", locationID: "Pyro::Akiro Cluster"), ["Riccite"])
        XCTAssertEqual(index.alsoHere(cannon, ore: "Iron", locationID: "Stanton::Lyria"), [])
    }

    func testAdmixturesNameTheirRock() {
        let akiro = Dictionary(uniqueKeysWithValues: index.page("Pyro::Akiro Cluster")!.ores.map { ($0.name, $0) })
        let heph = akiro["Hephaestanite"]!.rocks
        XCTAssertEqual(heph.count, 1)
        XCTAssertEqual(heph[0].rock, "Silicon"); XCTAssertEqual(heph[0].min, 4); XCTAssertEqual(heph[0].max, 10)
        XCTAssertEqual(akiro["Laranite"]!.rocks.map(\.rock), ["Riccite"])
        XCTAssertEqual(akiro["Copper"]!.rocks[0].hqMin, 5.7)
        XCTAssertEqual(akiro["Copper"]!.rocks[0].max, 90)
    }

    func testSearchAndCategories() {
        XCTAssertEqual(index.categories.first, BpIndex.all)
        XCTAssertTrue(index.search("greatsword").contains { $0.id == cannon.id })
        XCTAssertTrue(index.search("", category: "Ship weapon").allSatisfy { $0.category == "Ship weapon" })
        XCTAssertTrue(index.search("riccite titanium").contains { $0.id == cannon.id })
    }

    func testFormattingMatchesThePc() {
        XCTAssertEqual([0.64, 4.0, 44.0, 9.7, 0.005, -0.0].map { BpFormat.number($0) }, ["0.64", "4", "44", "9.7", "0.005", "0"])
        XCTAssertEqual(BpFormat.percentRange(44, 100), "44–100%")
        XCTAssertEqual(BpFormat.percentRange(5, 5), "5%")
        XCTAssertEqual([0.95, -0.4, 0.0].map { BpFormat.signedPercent($0) }, ["+95%", "−40%", "0%"])
        XCTAssertEqual(BpFormat.missionLine(BpMission(name: "Hard", rank: "Veteran", minimumReputation: 15000, chance: 1, systems: ["Sample"])),
                       "Veteran · rep 15000 · Sample")
        XCTAssertEqual(BpFormat.missionLine(BpMission(name: "Easy", rank: "Applicant", minimumReputation: 0, chance: 0.5, systems: ["Other", "Sample"])),
                       "Applicant · Other, Sample · 50% chance")
    }

    func testReferenceSearchFiltersTheMatchingMethodAndFindsLocations() {
        XCTAssertEqual(index.oreName(" TORITE (Ore)"), "Torite")
        XCTAssertNil(index.oreName("Salvage"))
        XCTAssertTrue(index.referenceOres("torite", method: "ship").contains { $0.name == "Torite" })
        XCTAssertTrue(index.referencePlaces("akiro hephaestanite", method: "ship").contains { $0.id == "Pyro::Akiro Cluster" })
        XCTAssertTrue(index.referencePlaces("akiro hephaestanite", method: "hand").isEmpty)
        XCTAssertTrue(index.referenceOres("not a real ore", method: BpIndex.all).isEmpty)
    }

    func testMaterialUsesAreExactAndIncludeUnmineableMaterials() {
        let name = index.materialNames.first { index.ore($0) == nil }!
        XCTAssertFalse(index.uses(name).isEmpty)
        XCTAssertTrue(index.uses(name).allSatisfy { $0.materials.contains { $0.name == name } })
        XCTAssertTrue(index.uses("not a real material").isEmpty)
        XCTAssertTrue(index.uses("Iron").contains { $0.name == "10-Series Greatsword Cannon" })
    }

    func testQualityInterpolatesClampsAndAddsDeltas() {
        let slot = BpQualitySlot(name: "Frame", minimumQuality: 0, modifiers: [
            BpModifier(propertyKey: "damage", propertyName: "Damage", startQuality: 0, endQuality: 500, modifierAtStart: 0.8, modifierAtEnd: 1, additive: nil),
            BpModifier(propertyKey: "damage", propertyName: "Damage", startQuality: 500, endQuality: 1000, modifierAtStart: 1, modifierAtEnd: 1.4, additive: nil)])
        let expected = [0.8, 0.8, 0.9, 1.0, 1.2, 1.4, 1.4]
        for (i, q) in [-1, 0, 250, 500, 750, 1000, 1100].enumerated() {
            XCTAssertEqual(BpQuality.slotEffects(slot, quality: q)["damage"]!.value, expected[i], accuracy: 0.00001)
        }
        let limited = BpQualitySlot(name: "Frame", minimumQuality: 750, modifiers: slot.modifiers)
        XCTAssertEqual(BpQuality.slotEffects(limited, quality: 0)["damage"]!.value, 1.2, accuracy: 0.00001)
        XCTAssertEqual(BpQuality.effects([slot, slot], qualities: [750, 750])[0].value, 1.4, accuracy: 0.00001)
        let additive = BpQualitySlot(name: "Pips", minimumQuality: 0, modifiers: [
            BpModifier(propertyKey: "power", propertyName: "Power", startQuality: 0, endQuality: 1000, modifierAtStart: 0, modifierAtEnd: 3, additive: true)])
        XCTAssertEqual(BpQuality.effects([additive, additive], qualities: [250, 250])[0].value, 2)
    }

    func testShippedQualityProfilesMatchScmdb() {
        let arms = index.blueprints.first { $0.name == "Aves Arms" }!
        let effects = Dictionary(uniqueKeysWithValues: BpQuality.effects(index.slots(arms), qualities: [1000, 1000, 1000]).map { ($0.name, $0) })
        XCTAssertEqual(effects["Damage Mitigation"]!.value, 1.1, accuracy: 0.00001)
        XCTAssertEqual(effects["Max Temp"]!.value, 1.2, accuracy: 0.00001)
        XCTAssertEqual(effects["Max Temp"]!.text, "×1.200 · +20.00%")
        let bp = index.blueprints.first { $0.name == "Metamaterial Test #146" }!
        XCTAssertEqual(index.slots(bp).map(\.minimumQuality), [700, 700])
        XCTAssertTrue(index.blueprints.allSatisfy { index.slots($0).count == Set($0.materials.compactMap(\.slot)).count })
    }

    func testBothChannelsAndCombinedFilters() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        for channel in ["live", "ptu"] {
            let data = try BpIndex.parse(Data(contentsOf: root.appendingPathComponent("shared/scmdb/\(channel)/blueprints.json")))
            XCTAssertEqual(data.channel, channel)       // the folder's identity: what the app loaded
            // Since 19.12 the LIVE folder holds the nearest set, PTU 5.0.0 (no LIVE 5.0 set in the mirror yet):
            // its label channel comes from dataChannel, the same value the manifest records.
            let manifest = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: root.appendingPathComponent("shared/scmdb/\(channel)/manifest.json"))) as? [String: Any])
            XCTAssertEqual(data.dataChannel, manifest["dataChannel"] as? String)
            var f = OreFilters(); f.system = "Stanton"; f.locationType = "moon"; f.method = "ship"; f.rarity = "rare"; f.chance = 1; f.content = 1; f.refinery = true
            let pages = data.filteredPages("", f)
            XCTAssertFalse(pages.isEmpty)
            for p in pages {
                XCTAssertEqual(p.system, "Stanton"); XCTAssertEqual(p.locationType, "moon"); XCTAssertFalse(p.refineries.isEmpty)
                for o in p.ores {
                    XCTAssertEqual(o.rarity, "rare")
                    XCTAssertTrue(o.rocks.allSatisfy { $0.method == "ship" && ($0.share ?? -1) >= 1 && ($0.min ?? -1) >= 1 })
                }
            }
            for o in data.filteredOres("", f) {
                XCTAssertEqual(Set(o.places.map(\.locationId)), Set(pages.filter { $0.ores.contains { $0.name == o.name } }.map(\.id)))
            }
            XCTAssertTrue(data.filteredOres("Pyro", f).isEmpty)
            XCTAssertEqual(data.filteredOres().count, data.ores.count)
            XCTAssertTrue(data.ores.values.contains { !($0.qualityBands ?? []).isEmpty })
            XCTAssertTrue(data.locationPages.contains { $0.ores.contains { $0.rocks.contains { $0.rareGroup == true } } })
            for sort in ["name", "chance", "content", "rarity", "places"] {
                var filter = OreFilters(); filter.sort = sort
                XCTAssertFalse(data.filteredPages("", filter).isEmpty)
                XCTAssertFalse(data.filteredOres("", filter).isEmpty)
            }
        }
        XCTAssertEqual(dataChannel(nil), "live"); XCTAssertEqual(dataChannel("PTU"), "ptu")
    }
    func testThresholdsCannotUseDifferentRocks() {
        let rocks = [BpRock(rock: "a", method: "ship", min: 1, max: 1, hqMin: nil, hqMax: nil, share: 90), BpRock(rock: "b", method: "ship", min: 90, max: 90, hqMin: nil, hqMax: nil, share: 1)]
        let o = BpLocationOre(name: "sample", rarity: nil, instability: nil, resistance: nil, signatures: nil, methods: nil, rocks: rocks)
        var f = OreFilters(); f.chance = 50; f.content = 50
        XCTAssertTrue(f.rocks(o).isEmpty)
    }
}
