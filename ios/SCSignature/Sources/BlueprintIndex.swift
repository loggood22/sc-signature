import Foundation

/// The generated SCMDB blueprint index (shared/scmdb/{live,ptu}/blueprints.json, schema 2), read as is.
/// Every join — missions, ore places ordered by best yield, "what else of this blueprint is here" — is
/// made once by tools/update_scmdb.py; this file only looks things up and formats them, exactly like
/// sc_signature/blueprints.py (PC) and BlueprintIndex.kt (Android).
struct BpIndex: Decodable {
    static let schema = 2
    static let all = "All"

    let schema: Int
    let channel: String
    /// The set really in this folder when it is the nearest set of another channel (LIVE 5.0 before the mirror had it).
    let dataChannel: String?
    let gameVersion: String
    let blueprints: [BpBlueprint]
    let ores: [String: BpOre]
    let routes: [String: [String: [String: [String]]]]
    let qualityProfiles: [String: [BpQualitySlot]]
    let locationPages: [BpLocationPage]
    private let pagesByID: [String: BpLocationPage]
    private let blueprintsByID: [String: BpBlueprint]
    /// "All" first, then categories by how many blueprints they hold.
    let categories: [String]

    private enum CodingKeys: String, CodingKey { case schema, channel, dataChannel, gameVersion, blueprints, ores, routes, locationPages, qualityProfiles }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        schema = try c.decode(Int.self, forKey: .schema)
        channel = try c.decodeIfPresent(String.self, forKey: .channel) ?? "live"
        dataChannel = try c.decodeIfPresent(String.self, forKey: .dataChannel)
        gameVersion = try c.decodeIfPresent(String.self, forKey: .gameVersion) ?? ""
        guard schema == Self.schema else {
            throw DecodingError.dataCorruptedError(forKey: .schema, in: c, debugDescription: "unsupported SCMDB blueprint index \(schema)")
        }
        blueprints = try c.decode([BpBlueprint].self, forKey: .blueprints)
        ores = try c.decodeIfPresent([String: BpOre].self, forKey: .ores) ?? [:]
        routes = try c.decodeIfPresent([String: [String: [String: [String]]]].self, forKey: .routes) ?? [:]
        qualityProfiles = try c.decodeIfPresent([String: [BpQualitySlot]].self, forKey: .qualityProfiles) ?? [:]
        locationPages = try c.decodeIfPresent([BpLocationPage].self, forKey: .locationPages) ?? []
        pagesByID = Dictionary(locationPages.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        blueprintsByID = Dictionary(blueprints.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        let counts = Dictionary(grouping: blueprints, by: { $0.category ?? "Other" }).mapValues(\.count)
        categories = [Self.all] + counts.keys.sorted { (counts[$0]!, $1.lowercased()) > (counts[$1]!, $0.lowercased()) }
    }

    static func parse(_ data: Data) throws -> BpIndex { try JSONDecoder().decode(BpIndex.self, from: data) }

    /// Every word must appear in the name, manufacturer, category or an ingredient.
    func search(_ query: String, category: String = BpIndex.all) -> [BpBlueprint] {
        let words = query.lowercased().split(separator: " ").map(String.init)
        return blueprints.filter { row in
            (category == Self.all || row.category == category) && words.allSatisfy { row.haystack.contains($0) }
        }
    }

    func blueprint(_ id: String) -> BpBlueprint? { blueprintsByID[id] }
    func ore(_ name: String) -> BpOre? { ores[name] }
    func page(_ id: String) -> BpLocationPage? { pagesByID[id] }

    var materialNames: [String] { Array(Set(blueprints.flatMap(\.materialNames))).sorted { $0.lowercased() < $1.lowercased() } }
    func uses(_ name: String) -> [BpBlueprint] { blueprints.filter { $0.materialNames.contains(name) } }
    func oreName(_ name: String) -> String? {
        let key = name.components(separatedBy: " (")[0].trimmingCharacters(in: .whitespaces).lowercased()
        return ores.keys.first { $0.lowercased() == key }
    }
    func slots(_ bp: BpBlueprint) -> [BpQualitySlot] { bp.qualityKey.flatMap { qualityProfiles[$0] } ?? [] }
    func referenceOres(_ query: String, method: String) -> [BpOre] {
        let words = query.lowercased().split(whereSeparator: { $0.isWhitespace }).map(String.init)
        return ores.values.filter { ore in
            let places = ore.places.filter { method == Self.all || ($0.methods ?? []).contains(method) }
            let text = ([ore.name] + places.map(\.title)).joined(separator: " ").lowercased()
            return !places.isEmpty && words.allSatisfy { text.contains($0) }
        }.sorted { $0.name.lowercased() < $1.name.lowercased() }
    }
    func referencePlaces(_ query: String, method: String) -> [BpLocationPage] {
        let words = query.lowercased().split(whereSeparator: { $0.isWhitespace }).map(String.init)
        return locationPages.filter { page in
            let ores = page.ores.filter { $0.rocks.contains { method == Self.all || $0.method == method } }
            let text = ([page.title] + ores.map(\.name)).joined(separator: " ").lowercased()
            return !ores.isEmpty && words.allSatisfy { text.contains($0) }
        }.sorted { $0.title.lowercased() < $1.title.lowercased() }
    }

    /// Other ingredients of this blueprint found at the same place (precomputed in the importer).
    func alsoHere(_ blueprint: BpBlueprint, ore: String, locationID: String) -> [String] {
        guard let key = blueprint.routeKey else { return [] }
        return routes[key]?[ore]?[locationID] ?? []
    }
}

struct BpBlueprint: Decodable, Identifiable {
    let id: String
    let name: String
    let manufacturer: String?
    let category: String?
    let subtypeLabel: String?
    let materials: [BpMaterial]
    let ores: [String]
    let routeKey: String?
    let qualityKey: String?
    let missionGroups: [BpMissionGroup]
    let haystack: String

    private enum CodingKeys: String, CodingKey { case id, name, manufacturer, category, subtypeLabel, materials, ores, routeKey, missionGroups, qualityKey }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decode(String.self, forKey: .name)
        manufacturer = try c.decodeIfPresent(String.self, forKey: .manufacturer)
        category = try c.decodeIfPresent(String.self, forKey: .category)
        subtypeLabel = try c.decodeIfPresent(String.self, forKey: .subtypeLabel)
        materials = try c.decodeIfPresent([BpMaterial].self, forKey: .materials) ?? []
        ores = try c.decodeIfPresent([String].self, forKey: .ores) ?? []
        routeKey = try c.decodeIfPresent(String.self, forKey: .routeKey)
        qualityKey = try c.decodeIfPresent(String.self, forKey: .qualityKey)
        missionGroups = try c.decodeIfPresent([BpMissionGroup].self, forKey: .missionGroups) ?? []
        haystack = ([name, manufacturer, category, subtypeLabel].compactMap { $0 } + materials.map(\.name)).joined(separator: " ").lowercased()
    }

    var detail: String { [category, subtypeLabel, manufacturer].compactMap { $0 }.joined(separator: " · ") }
    /// Ingredient names once each, in recipe order (a card's chips).
    var materialNames: [String] { materials.map(\.name).reduce(into: []) { if !$0.contains($1) { $0.append($1) } } }
}

struct BpMaterial: Decodable {
    let name: String
    let quantity: Double?
    let unit: String
    let minQuality: Double?
    let slot: String?
    let mineable: Bool
    let alternative: Bool

    private enum CodingKeys: String, CodingKey { case name, quantity, unit, minQuality, slot, mineable, alternative }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decode(String.self, forKey: .name)
        quantity = try c.decodeIfPresent(Double.self, forKey: .quantity)
        unit = try c.decodeIfPresent(String.self, forKey: .unit) ?? "SCU"
        minQuality = try c.decodeIfPresent(Double.self, forKey: .minQuality)
        slot = try c.decodeIfPresent(String.self, forKey: .slot)
        alternative = try c.decodeIfPresent(Bool.self, forKey: .alternative) ?? false
        mineable = try c.decodeIfPresent(Bool.self, forKey: .mineable) ?? false
    }
}

struct BpMissionGroup: Decodable { let giver: String; let missions: [BpMission] }

struct BpMission: Decodable {
    let name: String?
    let rank: String?
    let minimumReputation: Double?
    let chance: Double?
    let systems: [String]

    init(name: String?, rank: String?, minimumReputation: Double?, chance: Double?, systems: [String]) {
        self.name = name; self.rank = rank; self.minimumReputation = minimumReputation; self.chance = chance; self.systems = systems
    }
    private enum CodingKeys: String, CodingKey { case name, rank, minimumReputation, chance, systems }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decodeIfPresent(String.self, forKey: .name)
        rank = try c.decodeIfPresent(String.self, forKey: .rank)
        minimumReputation = try c.decodeIfPresent(Double.self, forKey: .minimumReputation)
        chance = try c.decodeIfPresent(Double.self, forKey: .chance)
        systems = try c.decodeIfPresent([String].self, forKey: .systems) ?? []
    }
}

struct BpOre: Decodable {
    let qualityBands: [Double]?
    let name: String
    let rarity: String?
    let instability: Double?
    let resistance: Double?
    let signatures: [String: Double]?
    let places: [BpPlace]
}

struct BpPlace: Decodable, Identifiable {
    let locationId: String
    let system: String?
    let location: String?
    let locationType: String?
    let methods: [String]?
    let bestRock: String?
    let bestMethod: String?
    let bestMin: Double?
    let bestMax: Double?
    let hqMin: Double?
    let hqMax: Double?
    let rockShare: Double?
    var id: String { locationId }
    var title: String { [system, location].compactMap { $0 }.joined(separator: " · ") }
    var bestRockContent: BpRock? {
        bestRock.map { BpRock(rock: $0, method: bestMethod ?? methods?.first ?? "ship", min: bestMin, max: bestMax, hqMin: hqMin, hqMax: hqMax, share: rockShare) }
    }
}

struct BpLocationPage: Decodable, Identifiable {
    let id: String
    let system: String?
    let location: String?
    let locationType: String?
    let ores: [BpLocationOre]
    let refineries: [BpRefinery]
    var title: String { [system, location].compactMap { $0 }.joined(separator: " · ") }
}

struct BpLocationOre: Decodable {
    let name: String
    let rarity: String?
    let instability: Double?
    let resistance: Double?
    let signatures: [String: Double]?
    let methods: [String]?
    let rocks: [BpRock]
}

/// One rock type at a place: the ore's share in it (all parts summed), its HQ part, and how common the rock is.
struct BpRock: Decodable {
    let rock: String
    let method: String
    let min: Double?
    let max: Double?
    let hqMin: Double?
    let hqMax: Double?
    let share: Double?
    var rareGroup: Bool? = nil
}

struct BpRefinery: Decodable { let name: String; let bonuses: [String: Double]? }

/// The same words and numbers as sc_signature/blueprints.py and BlueprintIndex.kt.
enum BpFormat {
    /// 0.64 -> "0.64", 4.0 -> "4", 9.7 -> "9.7"; never more than three decimals, never a comma.
    static func number(_ value: Double?) -> String {
        guard let value else { return "" }
        var text = String(format: "%.3f", locale: Locale(identifier: "en_US_POSIX"), value)
        while text.hasSuffix("0") { text.removeLast() }
        if text.hasSuffix(".") { text.removeLast() }
        return text == "-0" || text.isEmpty ? "0" : text
    }

    /// "0.64 SCU" for resources, "4 pcs" for item ingredients.
    static func quantity(_ material: BpMaterial) -> String {
        material.quantity.map { "\(number($0)) \(material.unit)" } ?? ""
    }

    static func percentRange(_ low: Double?, _ high: Double?) -> String {
        guard let low, let high else { return "" }
        return low == high ? "\(number(low))%" : "\(number(low))–\(number(high))%"
    }

    /// SCMDB keeps resistance as a fraction: 0.95 -> "+95%", -0.4 -> "−40%".
    static func signedPercent(_ fraction: Double?) -> String {
        guard let fraction else { return "" }
        let value = Int((fraction * 100).rounded())
        return value == 0 ? "0%" : "\(value > 0 ? "+" : "−")\(abs(value))%"
    }

    /// "Jr. Contractor · rep 800 · Pyro, Stanton · 50% chance"; rep is left out at 0 (the entry rank).
    static func missionLine(_ m: BpMission, rep: (String) -> String = { "rep \($0)" }, chance: (String) -> String = { "\($0)% chance" }) -> String {
        [m.rank,
         m.minimumReputation.flatMap { $0 > 0 ? rep(number($0)) : nil },
         m.systems.isEmpty ? nil : m.systems.joined(separator: ", "),
         m.chance.flatMap { $0 > 0 && $0 < 1 ? chance(number($0 * 100)) : nil }]
            .compactMap { $0 }.joined(separator: " · ")
    }
}


struct BpQualitySlot: Decodable {
    let name: String
    let minimumQuality: Int
    let modifiers: [BpModifier]
}
struct BpModifier: Decodable {
    let propertyKey: String
    let propertyName: String?
    let startQuality: Int
    let endQuality: Int
    let modifierAtStart: Double
    let modifierAtEnd: Double
    let additive: Bool?
}
struct BpEffect {
    let name: String
    var value: Double
    let additive: Bool
    var text: String {
        additive ? String(format: "%+.0f pips", locale: Locale(identifier: "en_US_POSIX"), value)
        : String(format: "×%.3f · %+.2f%%", locale: Locale(identifier: "en_US_POSIX"), value, (value - 1) * 100)
    }
}
enum BpQuality {
    static func slotEffects(_ slot: BpQualitySlot, quality: Int) -> [String: BpEffect] {
        let q = max(slot.minimumQuality, min(1000, max(0, quality)))
        let grouped = Dictionary(grouping: slot.modifiers.filter { !$0.propertyKey.isEmpty }, by: \.propertyKey)
        return grouped.mapValues { raw in
            let rows = raw.sorted { $0.startQuality < $1.startQuality }
            let m = rows.first { q >= $0.startQuality && q <= $0.endQuality } ?? (q < rows[0].startQuality ? rows[0] : rows.last!)
            let f = m.endQuality <= m.startQuality ? 0 : max(0, min(1, Double(q - m.startQuality) / Double(m.endQuality - m.startQuality)))
            return BpEffect(name: m.propertyName.flatMap { $0.isEmpty ? nil : $0 } ?? m.propertyKey,
                value: m.modifierAtStart + f * (m.modifierAtEnd - m.modifierAtStart), additive: m.additive ?? false)
        }
    }
    static func effects(_ slots: [BpQualitySlot], qualities: [Int]) -> [BpEffect] {
        var out: [String: BpEffect] = [:]
        for (i, slot) in slots.enumerated() {
            for (key, e) in slotEffects(slot, quality: i < qualities.count ? qualities[i] : 500) {
                let previous = out[key]?.value ?? (e.additive ? 0 : 1)
                out[key] = BpEffect(name: e.name, value: previous + e.value - (e.additive ? 0 : 1), additive: e.additive)
            }
        }
        return out.values.map { e in var r = e; if r.additive { r.value = floor(r.value + 0.5) }; return r }
            .sorted { $0.name.lowercased() < $1.name.lowercased() }
    }
}


func dataChannel(_ value: String?) -> String { ["PTU", "EPTU", "TECH-PREVIEW"].contains(value?.uppercased() ?? "") ? "ptu" : "live" }
let oreRarities = ["common", "uncommon", "rare", "epic", "legendary"]
struct OreFilters {
    var system = BpIndex.all
    var locationType = BpIndex.all
    var method = BpIndex.all
    var rarity = BpIndex.all
    var chance = 0.0
    var content = 0.0
    var refinery = false
    var sort = "name"
    func rocks(_ o: BpLocationOre) -> [BpRock] {
        if rarity != BpIndex.all && o.rarity != rarity { return [] }
        return o.rocks.filter { (method == BpIndex.all || $0.method == method) && (chance == 0 || ($0.share ?? -1) >= chance) && (content == 0 || ($0.min ?? -1) >= content) }
    }
    func page(_ p: BpLocationPage) -> Bool { (system == BpIndex.all || p.system == system) && (locationType == BpIndex.all || p.locationType == locationType) && (!refinery || !p.refineries.isEmpty) }
    func score(_ rocks: [BpRock], _ rarity: String?, _ count: Int) -> Double {
        switch sort {
        case "chance": return rocks.map { $0.share ?? 0 }.max() ?? 0
        case "content": return rocks.map { $0.min ?? 0 }.max() ?? 0
        case "rarity": return Double(oreRarities.firstIndex(of: rarity ?? "") ?? -1)
        case "places": return Double(count)
        default: return 0
        }
    }
}
extension BpIndex {
    func filteredPages(_ query: String = "", _ f: OreFilters = OreFilters()) -> [BpLocationPage] {
        let words = query.lowercased().split(whereSeparator: { $0.isWhitespace })
        return locationPages.filter { f.page($0) }.compactMap { p in
            var rows = p.ores.compactMap { o -> BpLocationOre? in
                let rocks = f.rocks(o)
                return rocks.isEmpty ? nil : BpLocationOre(name: o.name, rarity: o.rarity, instability: o.instability, resistance: o.resistance, signatures: o.signatures, methods: o.methods, rocks: rocks)
            }
            rows.sort { a, b in
                let x = f.score(a.rocks, a.rarity, ores[a.name]?.places.count ?? 0), y = f.score(b.rocks, b.rarity, ores[b.name]?.places.count ?? 0)
                return x == y ? a.name.lowercased() < b.name.lowercased() : x > y
            }
            let text = ([p.title] + rows.map(\.name)).joined(separator: " ").lowercased()
            guard !rows.isEmpty && words.allSatisfy({ text.contains($0) }) else { return nil }
            return BpLocationPage(id: p.id, system: p.system, location: p.location, locationType: p.locationType, ores: rows, refineries: p.refineries)
        }.sorted { a, b in
            func score(_ p: BpLocationPage) -> Double {
                let rarity = p.ores.max { (oreRarities.firstIndex(of: $0.rarity ?? "") ?? -1) < (oreRarities.firstIndex(of: $1.rarity ?? "") ?? -1) }?.rarity
                return f.score(p.ores.flatMap(\.rocks), rarity, p.ores.count)
            }
            let x = score(a), y = score(b)
            return x == y ? a.title.lowercased() < b.title.lowercased() : x > y
        }
    }
    func filteredOres(_ query: String = "", _ f: OreFilters = OreFilters()) -> [BpOre] {
        let pages = filteredPages("", f)
        let words = query.lowercased().split(whereSeparator: { $0.isWhitespace })
        func rocks(_ o: BpOre, _ id: String? = nil) -> [BpRock] { pages.filter { id == nil || $0.id == id }.flatMap { $0.ores.filter { $0.name == o.name }.flatMap(\.rocks) } }
        return ores.values.compactMap { o in
            let ids = Set(pages.filter { $0.ores.contains { $0.name == o.name } }.map(\.id))
            let places = o.places.filter { ids.contains($0.locationId) }.sorted { a, b in
                let x = f.score(rocks(o, a.locationId), o.rarity, ids.count), y = f.score(rocks(o, b.locationId), o.rarity, ids.count)
                return x == y ? a.title.lowercased() < b.title.lowercased() : x > y
            }
            let text = ([o.name] + places.map(\.title)).joined(separator: " ").lowercased()
            guard !places.isEmpty && words.allSatisfy({ text.contains($0) }) else { return nil }
            return BpOre(qualityBands: o.qualityBands, name: o.name, rarity: o.rarity, instability: o.instability, resistance: o.resistance, signatures: o.signatures, places: places)
        }.sorted { a, b in
            let x = f.score(rocks(a), a.rarity, a.places.count), y = f.score(rocks(b), b.rarity, b.places.count)
            return x == y ? a.name.lowercased() < b.name.lowercased() : x > y
        }
    }
}
