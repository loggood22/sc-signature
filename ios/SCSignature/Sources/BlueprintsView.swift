import SwiftUI

/// One page of the chain: list -> blueprint -> ingredient (ore) -> place.
enum BpPage: Hashable {
    case resource(String)
    case referencePlace(String)
    case blueprint(String)
    case ore(String, String)
    case location(String, String, String)
}

/// Parsed once per process (the index is ~3.6 MB of JSON) and off the main thread.
@MainActor final class BlueprintStore: ObservableObject {
    static let shared = BlueprintStore()
    @Published private(set) var index: BpIndex?
    @Published private(set) var failed = false
    private var requested = ""
    private var cache: [String: BpIndex] = [:]
    func load(_ channel: String) {
        guard requested != channel else { return }
        requested = channel
        index = cache[channel]; failed = false
        if index != nil { return }
        Task.detached(priority: .userInitiated) {
            let parsed = Bundle.main.url(forResource: "blueprints", withExtension: "json", subdirectory: "scmdb/" + channel)
                .flatMap { try? Data(contentsOf: $0) }.flatMap { try? BpIndex.parse($0) }
            await MainActor.run {
                if let parsed { self.cache[channel] = parsed }
                if self.requested == channel { self.index = parsed; self.failed = parsed == nil }
            }
        }
    }
}

/// The data's author agreed to exactly this attribution: it is not translated.
let blueprintDataCredit = "Data: SCMDB (scmdb.net)"

/// Blueprints tab: blueprint -> how to get it -> ingredient -> where to mine (best yield first, other
/// ingredients of the same blueprint marked "HERE TOO") -> the place with all its ores.
/// Every page of the chain stays alive under the one on top, so Back returns to the same scroll position.
struct BlueprintsView: View {
    @Environment(\.theme) private var t
    @StateObject private var store = BlueprintStore.shared
    @State private var mode = "blueprints"
    @State private var referenceQuery = ""
    @State private var materialQuery = ""
    @State private var byPlace = false
    @State private var filters = OreFilters()
    @AppStorage("oreDataChannel") private var userChannel = "live"
    @State private var query = ""
    @State private var category = BpIndex.all
    @State private var stack: [BpPage] = []
    let seedQuery: String
    var seedSequence: Int = 0
    var padding: CGFloat = 14
    var onSeedConsumed: () -> Void = {}
    var oresTab = false
    var pcChannel: String? = nil
    var seedBlueprint: String? = nil
    var onBlueprintConsumed: () -> Void = {}
    var onOpenOre: (String) -> Void = { _ in }
    var onOpenBlueprint: (String) -> Void = { _ in }
    private var channel: String { pcChannel?.isEmpty == false ? dataChannel(pcChannel) : userChannel }

    private var currentIndex: BpIndex? { store.index?.channel == channel ? store.index : nil }

    var body: some View {
        ZStack(alignment: .topLeading) {
            layer(visible: stack.isEmpty) { listPage }
            ForEach(Array(stack.enumerated()), id: \.offset) { i, page in
                layer(visible: i == stack.count - 1) { pageView(page) }
            }
        }
        .onAppear { if oresTab { mode = "reference" }; store.load(channel) }
        .onChange(of: channel) { _, _ in stack = []; store.load(channel) }
        .onChange(of: seedBlueprint) { _, _ in openBlueprintSeed() }
        .onChange(of: seedSequence) { _, _ in openReferenceSeed() }
        .onChange(of: seedQuery, initial: true) { _, _ in openReferenceSeed() }
        .onChange(of: currentIndex == nil, initial: true) { _, missing in if !missing { openReferenceSeed(); openBlueprintSeed(); openFromLaunchArguments() } }
    }

    private func layer<Content: View>(visible: Bool, @ViewBuilder _ content: () -> Content) -> some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
                Text(blueprintDataCredit + " · " + (currentIndex?.dataChannel ?? channel).uppercased() + " " + (currentIndex?.gameVersion.components(separatedBy: "-").first ?? "")).font(t.font(Q.s)).foregroundStyle(t.dim)
                if pcChannel?.isEmpty != false {
                    HStack {
                        ForEach(["live", "ptu"], id: \.self) { id in
                            Button { userChannel = id } label: { BpChip(text: (channel == id ? "✓ " : "") + id.uppercased(), strong: channel == id) }.buttonStyle(.plain)
                        }
                    }
                }
                content()
            }
                .padding(.horizontal, padding).padding(.vertical, 12)
        }
        .opacity(visible ? 1 : 0).allowsHitTesting(visible).accessibilityHidden(!visible)
    }

    @ViewBuilder private func pageView(_ page: BpPage) -> some View {
        if let index = currentIndex {
            switch page {
            case .resource(let name):
                ResourcePage(index: index, name: name, filters: mode == "reference" ? filters : OreFilters(), initialUses: mode == "materials", back: back,
                    openBlueprint: { if oresTab { onOpenBlueprint($0.id) } else { stack.append(.blueprint($0.id)) } }, openPlace: { stack.append(.referencePlace($0)) }, openReference: oresTab ? nil : { onOpenOre(name) })
                    .id("resource:\(mode):\(name)")
            case .referencePlace(let id):
                if let p = index.filteredPages("", mode == "reference" ? filters : OreFilters()).first(where: { $0.id == id }) { ReferencePlacePage(page: p, filters: mode == "reference" ? filters : OreFilters(), back: back) { stack.append(.resource($0)) } }
            case .blueprint(let id):
                if let bp = index.blueprint(id) { BlueprintPage(bp: bp, slots: index.slots(bp), back: back) { name in
                    stack.append(index.ore(name) != nil ? .ore(id, name) : .resource(name))
                } }
            case .ore(let id, let ore):
                if let bp = index.blueprint(id), let row = index.ore(ore) {
                    OrePage(index: index, bp: bp, ore: row, back: back, openReference: { onOpenOre(ore) }) { stack.append(.location(id, ore, $0)) }
                }
            case .location(let id, let ore, let locationID):
                if let bp = index.blueprint(id), let page = index.page(locationID) {
                    LocationPage(index: index, bp: bp, oreName: ore, page: page, back: back)
                }
            }
        }
    }

    private func openBlueprintSeed() {
        guard !oresTab, let id = seedBlueprint, currentIndex?.channel == channel else { return }
        mode = "blueprints"; stack = [.blueprint(id)]; onBlueprintConsumed()
    }

    private func back() { if !stack.isEmpty { stack.removeLast() } }

    private func openReferenceSeed() {
        guard !seedQuery.isEmpty, let index = currentIndex, index.channel == channel else { return }
        mode = "reference"; filters = OreFilters()
        if let name = index.oreName(seedQuery) { stack = [.resource(name)]; referenceQuery = "" }
        else { referenceQuery = seedQuery; stack = [] }
        onSeedConsumed()
    }

    @ViewBuilder private var listPage: some View {
        if !oresTab { ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                modeChip("blueprints", L("Blueprints"))
                modeChip("materials", L("Materials"))
            }
        }
        }
        if mode == "blueprints" { blueprintList }
        else if let index = currentIndex {
            if mode == "materials" {
                MaterialList(index: index, query: $materialQuery) { stack.append(.resource($0)) }
            } else {
                ReferenceList(index: index, query: $referenceQuery, byPlace: $byPlace, filters: $filters,
                    openOre: { stack.append(.resource($0)) }, openPlace: { stack.append(.referencePlace($0)) })
            }
        }
    }

    private func modeChip(_ id: String, _ title: String) -> some View {
        Button { mode = id } label: { BpChip(text: (mode == id ? "✓ " : "") + title, strong: mode == id) }.buttonStyle(.plain)
    }

    @ViewBuilder private var blueprintList: some View {
        let rows = currentIndex?.search(query, category: category) ?? []
        QSection(title: L("Blueprints")) {
            TextField(L("Search: item, maker or ore"), text: $query)
                .font(t.font(Q.m)).foregroundStyle(t.text).autocorrectionDisabled().textInputAutocapitalization(.never)
                .padding(.horizontal, 10).padding(.vertical, 9)
                .background(t.panel).overlay(Rectangle().stroke(t.line, lineWidth: 1))
            if let index = currentIndex {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(index.categories, id: \.self) { name in
                            let label = name == BpIndex.all ? L("All") : name
                            Button { category = name } label: { BpChip(text: name == category ? "✓ " + label : label, strong: name == category) }
                                .buttonStyle(.plain)
                        }
                    }
                }
                Text(L("%ld blueprints", rows.count)).font(t.font(Q.s)).foregroundStyle(t.dim)
            } else {
                Text(store.failed ? L("No bundled blueprint data.") : L("Reading blueprint data…")).font(t.font(Q.m)).foregroundStyle(t.dim)
            }
        }
        if currentIndex != nil && rows.isEmpty { Text(L("Nothing matches.")).font(t.font(Q.m)).foregroundStyle(t.dim) }
        ForEach(rows) { row in
            Button { stack = [.blueprint(row.id)] } label: { BlueprintCard(bp: row) }.buttonStyle(.plain)
        }
    }

    /// Screenshot runs only: -bpOpen <blueprint name> [-bpOre <ore>] [-bpLocation first|<id>].
    private func openFromLaunchArguments() {
        let d = UserDefaults.standard
        guard let index = currentIndex else { return }
        if let requested = d.string(forKey: "libMode") {
            mode = requested
            if let name = d.string(forKey: "refOre") { stack = [.resource(name)] }
            else if let id = d.string(forKey: "refPlace") { stack = [.referencePlace(id)] }
            else if let name = d.string(forKey: "material") { stack = [.resource(name)] }
            byPlace = d.bool(forKey: "refByPlace")
            filters.method = d.string(forKey: "refMethod") ?? BpIndex.all
            return
        }
        guard let name = d.string(forKey: "bpOpen"),
              let bp = index.blueprints.first(where: { $0.name.localizedCaseInsensitiveContains(name) }) else { return }
        var pages: [BpPage] = [.blueprint(bp.id)]
        let wantsOre = d.string(forKey: "bpOre"), wantsLocation = d.string(forKey: "bpLocation")
        if wantsOre != nil || wantsLocation != nil,
           let ore = wantsOre ?? bp.ores.first(where: { o in index.ore(o)?.places.contains { !index.alsoHere(bp, ore: o, locationID: $0.locationId).isEmpty } == true }) {
            pages.append(.ore(bp.id, ore))
            let location = wantsLocation == "first"
                ? index.ore(ore)?.places.first(where: { !index.alsoHere(bp, ore: ore, locationID: $0.locationId).isEmpty })?.locationId
                : wantsLocation
            if let location { pages.append(.location(bp.id, ore, location)) }
        }
        stack = pages
    }
}

// MARK: - building blocks

func bpMethod(_ method: String) -> String {
    switch method { case "ROC": return L("ROC"); case "hand": return L("Hand"); default: return L("Ship") }
}

func bpRockText(_ rock: BpRock, share: Bool = true) -> String {
    var text = "\(bpMethod(rock.method))\(rock.rareGroup == true ? " · " + L("Rare ship group") : "") · \(L("%@ rock", rock.rock)) \(BpFormat.percentRange(rock.min, rock.max))"
    if rock.hqMin != nil { text += " (\(L("HQ %@", BpFormat.percentRange(rock.hqMin, rock.hqMax))))" }
    if share, let s = rock.share { text += " · " + L("%@%% of rocks here", BpFormat.number(s)) }
    return text
}

/// A word in a frame. "HERE TOO" is a framed word with a ◆, never a colour alone (the owner is colour-blind).
struct BpChip: View {
    @Environment(\.theme) private var t
    let text: String
    var strong = false
    var body: some View {
        Text(text).font(t.font(Q.s, strong ? .bold : .medium)).foregroundStyle(strong ? t.accent : t.text).lineLimit(2)
            .padding(.horizontal, 8).padding(.vertical, 3)
            .background(strong ? t.accent.opacity(0.10) : t.panel)
            .overlay(Rectangle().stroke(strong ? t.accent : t.line, lineWidth: 1))
    }
}

/// A framed card; tappable ones carry a chevron, so the action is not told by colour alone.
struct BpCard<Content: View>: View {
    @Environment(\.theme) private var t
    var chevron = false
    @ViewBuilder var content: Content
    var body: some View {
        HStack(alignment: .center, spacing: 10) {
            VStack(alignment: .leading, spacing: 4) { content }.frame(maxWidth: .infinity, alignment: .leading)
            if chevron { Image(systemName: "chevron.right").font(.system(size: 15, weight: .bold)).foregroundStyle(t.accent) }
        }
        .padding(.horizontal, 12).padding(.vertical, 10)
        .background(t.panel).overlay(Rectangle().stroke(t.line, lineWidth: 1))
        .contentShape(Rectangle())
    }
}

private struct BpSectionTitle: View {
    let title: String
    var trailing: String? = nil
    var body: some View { QSection(title: title, trailing: trailing, titleLines: 2) { EmptyView() }.padding(.top, 8) }
}

private struct BpHeader: View {
    @Environment(\.theme) private var t
    let title: String
    let subtitle: String?
    let back: () -> Void
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Button(action: back) {
                HStack(spacing: 4) { Image(systemName: "chevron.left").font(.system(size: 15, weight: .bold)); Text(L("Back")).font(t.font(Q.m, .bold)) }
                    .foregroundStyle(t.accent).padding(.vertical, 6).padding(.trailing, 24).contentShape(Rectangle())
            }.buttonStyle(.plain)
            Text(title).font(t.font(24, .bold, heading: true)).foregroundStyle(t.text).fixedSize(horizontal: false, vertical: true)
            if let subtitle, !subtitle.isEmpty { Text(subtitle).font(t.font(Q.s)).foregroundStyle(t.dim) }
        }
    }
}

private struct BpFacts: View {
    @Environment(\.theme) private var t
    let rarity: String?
    let signatures: [String: Double]?
    let instability: Double?
    let resistance: Double?
    private var facts: [(String, String)] {
        var out: [(String, String)] = []
        if let rarity { out.append((L("Rarity"), rarity.capitalized)) }
        for (method, value) in (signatures ?? [:]).sorted(by: { $0.key < $1.key }) {
            out.append(("\(L("Scan signature")) · \(bpMethod(method))", BpFormat.number(value)))
        }
        if let instability { out.append((L("Instability"), BpFormat.number(instability))) }
        if let resistance { out.append((L("Resistance"), BpFormat.signedPercent(resistance))) }
        return out
    }
    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 96), alignment: .leading)], alignment: .leading, spacing: 8) {
            ForEach(facts, id: \.0) { label, value in
                VStack(alignment: .leading, spacing: 1) {
                    Text(label.uppercased()).font(t.font(11, .medium)).tracking(0.6).foregroundStyle(t.dim).lineLimit(2).fixedSize(horizontal: false, vertical: true)
                    Text(value).font(t.font(Q.m, .semibold)).monospacedDigit().foregroundStyle(t.text)
                }
            }
        }
    }
}

// MARK: - pages

private struct BlueprintCard: View {
    @Environment(\.theme) private var t
    let bp: BpBlueprint
    var body: some View {
        BpCard(chevron: true) {
            Text(bp.name).font(t.font(Q.m, .semibold)).foregroundStyle(t.text).multilineTextAlignment(.leading)
            if !bp.detail.isEmpty { Text(bp.detail).font(t.font(Q.s)).foregroundStyle(t.dim) }
            BpFlow(spacing: 6) { ForEach(bp.materialNames, id: \.self) { BpChip(text: $0) } }.padding(.top, 2)
        }
    }
}

private struct BlueprintPage: View {
    @Environment(\.theme) private var t
    let bp: BpBlueprint
    let slots: [BpQualitySlot]
    let back: () -> Void
    let openOre: (String) -> Void

    @ViewBuilder private func ingredient(_ m: BpMaterial) -> some View {
        BpCard(chevron: true) {
            HStack(alignment: .firstTextBaseline) {
                Text((m.alternative ? L("OR") + " " : "") + m.name).font(t.font(Q.m, .semibold)).foregroundStyle(m.mineable ? t.text : t.dim)
                Spacer(minLength: 8)
                Text(BpFormat.quantity(m)).font(t.font(Q.m, .semibold)).monospacedDigit().foregroundStyle(t.text)
            }
            let extra = [m.slot, m.minQuality.flatMap { $0 > 1 ? L("min quality %@", BpFormat.number($0)) : nil }].compactMap { $0 }
            if !extra.isEmpty { Text(extra.joined(separator: " · ")).font(t.font(Q.s)).foregroundStyle(t.dim) }
        }
    }

    var body: some View {
        BpHeader(title: bp.name, subtitle: bp.detail, back: back)
        QualityPlanner(slots: slots).id(bp.id)
        BpSectionTitle(title: L("Ingredients"))
        ForEach(Array(bp.materials.enumerated()), id: \.offset) { i, m in
            Button { openOre(m.name) } label: { ingredient(m) }.buttonStyle(.plain)
                .accessibilityIdentifier("bp.ingredient.\(i)")
        }
        BpSectionTitle(title: L("How to get"))
        if bp.missionGroups.isEmpty { Text(L("No contract in the SCMDB data gives this blueprint.")).font(t.font(Q.m)).foregroundStyle(t.dim) }
        // Givers uniquely identify mission groups; numeric offsets collide with
        // the ingredient ForEach above when both flatten into the page's LazyVStack.
        ForEach(Array(bp.missionGroups.enumerated()), id: \.element.giver) { g, group in
            BpCard {
                Text(group.giver).font(t.font(Q.m, .bold)).foregroundStyle(t.accent)
                    .accessibilityIdentifier("bp.giver.\(g)")
                ForEach(Array(group.missions.enumerated()), id: \.offset) { i, mission in
                    VStack(alignment: .leading, spacing: 1) {
                        Text(mission.name ?? "—").font(t.font(Q.m)).foregroundStyle(t.text)
                            .accessibilityIdentifier("bp.mission.\(g).\(i)")
                        let line = BpFormat.missionLine(mission, rep: { L("rep %@", $0) }, chance: { L("%@%% chance", $0) })
                        if !line.isEmpty { Text(line).font(t.font(Q.s)).foregroundStyle(t.dim) }
                    }.padding(.top, 3)
                }
            }
        }
    }
}

private struct OrePage: View {
    @Environment(\.theme) private var t
    let index: BpIndex
    let bp: BpBlueprint
    let ore: BpOre
    let back: () -> Void
    let openReference: () -> Void
    let openLocation: (String) -> Void
    var body: some View {
        BpHeader(title: ore.name, subtitle: L("Where to mine · for %@", bp.name), back: back)
        BpFacts(rarity: ore.rarity, signatures: ore.signatures, instability: ore.instability, resistance: ore.resistance).padding(.top, 4)
        Button(action: openReference) { BpChip(text: L("Ore reference ›")) }.buttonStyle(.plain)
        BpSectionTitle(title: L("Where to mine"), trailing: "\(ore.places.count)")
        ForEach(ore.places) { place in
            let others = index.alsoHere(bp, ore: ore.name, locationID: place.locationId)
            Button { openLocation(place.locationId) } label: {
                BpCard(chevron: true) {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text(place.title).font(t.font(Q.m, .semibold)).foregroundStyle(t.text)
                        if let type = place.locationType { Text(type).font(t.font(Q.s)).foregroundStyle(t.dim) }
                    }
                    if let rock = place.bestRockContent { Text(bpRockText(rock)).font(t.font(Q.s)).foregroundStyle(t.dim) }
                    if !others.isEmpty { BpChip(text: "◆ " + L("HERE TOO: %@", others.joined(separator: ", ")), strong: true).padding(.top, 2) }
                }
            }.buttonStyle(.plain)
        }
    }
}

private struct LocationPage: View {
    @Environment(\.theme) private var t
    let index: BpIndex
    let bp: BpBlueprint
    let oreName: String
    let page: BpLocationPage
    let back: () -> Void
    private var wanted: [String] { [oreName] + index.alsoHere(bp, ore: oreName, locationID: page.id) }
    private var byName: [String: BpLocationOre] { Dictionary(page.ores.map { ($0.name, $0) }, uniquingKeysWith: { a, _ in a }) }

    private func stats(_ ore: BpLocationOre) -> String {
        let signatures = (ore.signatures ?? [:]).values.sorted().map { BpFormat.number($0) }
        return [ore.instability.map { "\(L("Instability")) \(BpFormat.number($0))" },
                ore.resistance.map { "\(L("Resistance")) \(BpFormat.signedPercent($0))" },
                signatures.isEmpty ? nil : "RS " + signatures.joined(separator: "/")]
            .compactMap { $0 }.joined(separator: " · ")
    }

    private func bonus(_ refinery: BpRefinery) -> [String] {
        wanted.compactMap { name in
            refinery.bonuses?[name].map { "\(name) \($0 > 0 ? "+" : $0 < 0 ? "−" : "")\(BpFormat.number(abs($0)))%" }
        }
    }

    var body: some View {
        BpHeader(title: page.title, subtitle: [page.locationType, L("for %@", bp.name)].compactMap { $0 }.joined(separator: " · "), back: back)
        BpSectionTitle(title: L("For this blueprint, here"))
        BpCard {
            ForEach(wanted, id: \.self) { name in
                if let best = byName[name]?.rocks.first {
                    VStack(alignment: .leading, spacing: 3) {
                        BpChip(text: "◆ " + name, strong: true)
                        Text(bpRockText(best)).font(t.font(Q.s)).foregroundStyle(t.text)
                    }.padding(.vertical, 2)
                }
            }
        }
        BpSectionTitle(title: L("All ores here"), trailing: "\(page.ores.count)")
        ForEach(page.ores, id: \.name) { ore in
            let mine = wanted.contains(ore.name)
            BpCard {
                HStack(alignment: .firstTextBaseline) {
                    Text((mine ? "◆ " : "") + ore.name).font(t.font(Q.m, .semibold)).foregroundStyle(mine ? t.accent : t.text)
                    Spacer(minLength: 8)
                    if let rarity = ore.rarity { Text(rarity.capitalized).font(t.font(Q.s)).foregroundStyle(t.dim) }
                }
                ForEach(Array(ore.rocks.enumerated()), id: \.offset) { _, rock in Text(bpRockText(rock)).font(t.font(Q.s)).foregroundStyle(t.text) }
                let line = stats(ore)
                if !line.isEmpty { Text(line).font(t.font(Q.s)).foregroundStyle(t.dim) }
            }
        }
        if !page.refineries.isEmpty {
            BpSectionTitle(title: L("Refineries in %@", page.system ?? ""))
            BpCard {
                ForEach(Array(page.refineries.enumerated()), id: \.offset) { _, refinery in
                    let gains = bonus(refinery)
                    HStack(alignment: .firstTextBaseline) {
                        Text(refinery.name).font(t.font(Q.m)).foregroundStyle(gains.isEmpty ? t.dim : t.text)
                        Spacer(minLength: 8)
                        if !gains.isEmpty { Text(gains.joined(separator: ", ")).font(t.font(Q.s)).foregroundStyle(t.text).multilineTextAlignment(.trailing) }
                    }.padding(.vertical, 1)
                }
            }
        }
    }
}

/// Wrapping row of chips.
struct BpFlow: Layout {
    var spacing: CGFloat = 6
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? .infinity
        var x: CGFloat = 0, y: CGFloat = 0, line: CGFloat = 0, widest: CGFloat = 0
        for view in subviews {
            let size = view.sizeThatFits(.unspecified)
            if x > 0 && x + size.width > width { y += line + spacing; x = 0; line = 0 }
            x += size.width + spacing; line = max(line, size.height); widest = max(widest, x - spacing)
        }
        return subviews.isEmpty ? .zero : CGSize(width: proposal.width ?? widest, height: y + line)
    }
    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x = bounds.minX, y = bounds.minY, line: CGFloat = 0
        for view in subviews {
            let size = view.sizeThatFits(.unspecified)
            if x > bounds.minX && x + size.width > bounds.maxX { x = bounds.minX; y += line + spacing; line = 0 }
            view.place(at: CGPoint(x: x, y: y), proposal: .unspecified)
            x += size.width + spacing; line = max(line, size.height)
        }
    }
}


private func bpLocationType(_ type: String?) -> String {
    switch type {
    case "belt": return L("Belt"); case "lagrange": return L("Lagrange")
    case "moon": return L("Moon"); case "planet": return L("Planet")
    case "cluster": return L("Cluster"); case "cave": return L("Cave")
    case "event": return L("Event"); default: return type ?? "—"
    }
}

private struct LibrarySearch: View {
    @Environment(\.theme) private var t
    @Binding var query: String
    var material = false
    var body: some View {
        TextField(material ? L("Search materials") : L("Search: ore, place, system"), text: $query)
            .font(t.font(Q.m)).foregroundStyle(t.text).autocorrectionDisabled().textInputAutocapitalization(.never)
            .padding(10).background(t.panel).overlay(Rectangle().stroke(t.line, lineWidth: 1))
    }
}

private struct MaterialList: View {
    @Environment(\.theme) private var t
    let index: BpIndex
    @Binding var query: String
    let open: (String) -> Void
    private var rows: [String] {
        let words = query.lowercased().split(whereSeparator: { $0.isWhitespace })
        return index.materialNames.filter { name in words.allSatisfy { name.lowercased().contains($0) } }
    }
    var body: some View {
        LibrarySearch(query: $query, material: true)
        Text(L("%ld results", rows.count)).font(t.font(Q.s)).foregroundStyle(t.dim)
        if rows.isEmpty { Text(L("Nothing matches.")).font(t.font(Q.m)).foregroundStyle(t.dim) }
        ForEach(rows, id: \.self) { name in
            Button { open(name) } label: {
                BpCard(chevron: true) {
                    Text(name).font(t.font(Q.m, .semibold)).foregroundStyle(t.text)
                    Text(L("%ld blueprints", index.uses(name).count)).font(t.font(Q.s)).foregroundStyle(t.dim)
                }
            }.buttonStyle(.plain)
        }
    }
}

private struct ReferenceList: View {
    @Environment(\.theme) private var t
    let index: BpIndex
    @Binding var query: String
    @Binding var byPlace: Bool
    @Binding var filters: OreFilters
    let openOre: (String) -> Void
    let openPlace: (String) -> Void
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
        HStack(spacing: 6) {
            Button { byPlace = false } label: { BpChip(text: (!byPlace ? "✓ " : "") + L("By ore"), strong: !byPlace) }
            Button { byPlace = true } label: { BpChip(text: (byPlace ? "✓ " : "") + L("By place"), strong: byPlace) }
        }.buttonStyle(.plain)
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach([BpIndex.all, "ship", "ROC", "hand"], id: \.self) { id in
                    let label = id == BpIndex.all ? L("All") : bpMethod(id)
                    Button { filters.method = id } label: { BpChip(text: (filters.method == id ? "✓ " : "") + label, strong: filters.method == id) }.buttonStyle(.plain)
                }
            }
        }
        OreFilterControls(index: index, filters: $filters) { query = "" }
        LibrarySearch(query: $query)
        if byPlace { placeRows } else { oreRows }
        }
    }
    @ViewBuilder private var placeRows: some View {
        let rows = index.filteredPages(query, filters)
        Text(L("%ld results", rows.count)).font(t.font(Q.s)).foregroundStyle(t.dim)
        if rows.isEmpty { Text(L("Nothing matches.")).font(t.font(Q.m)).foregroundStyle(t.dim) }
        ForEach(rows) { p in
            Button { openPlace(p.id) } label: { BpCard(chevron: true) {
                Text(p.title).font(t.font(Q.m, .semibold)).foregroundStyle(t.text)
                Text(bpLocationType(p.locationType)).font(t.font(Q.s)).foregroundStyle(t.dim)
            } }.buttonStyle(.plain)
        }
    }
    @ViewBuilder private var oreRows: some View {
        let rows = index.filteredOres(query, filters)
        Text(L("%ld results", rows.count)).font(t.font(Q.s)).foregroundStyle(t.dim)
        if rows.isEmpty { Text(L("Nothing matches.")).font(t.font(Q.m)).foregroundStyle(t.dim) }
        ForEach(rows, id: \.name) { o in
            Button { openOre(o.name) } label: { BpCard(chevron: true) {
                Text(o.name).font(t.font(Q.m, .semibold)).foregroundStyle(t.text)
                Text(L("%ld places", o.places.count)).font(t.font(Q.s)).foregroundStyle(t.dim)
            } }.buttonStyle(.plain)
        }
    }
}

private struct ReferenceRock: View {
    @Environment(\.theme) private var t
    let rock: BpRock
    var body: some View {
        let chance = rock.share.map { BpFormat.number($0) + "%" } ?? "—"
        Text("\(bpMethod(rock.method))\(rock.rareGroup == true ? " · " + L("Rare ship group") : "") · \(rock.rock) · \(L("Chance")): \(chance) · \(L("Ore content")): \(BpFormat.percentRange(rock.min, rock.max))")
            .font(t.font(Q.s)).foregroundStyle(t.text).fixedSize(horizontal: false, vertical: true)
    }
}

private struct ResourcePage: View {
    @Environment(\.theme) private var t
    let index: BpIndex
    let name: String
    let filters: OreFilters
    let back: () -> Void
    let openBlueprint: (BpBlueprint) -> Void
    let openPlace: (String) -> Void
    private let openReference: (() -> Void)?
    @State private var showUses: Bool
    init(index: BpIndex, name: String, filters: OreFilters, initialUses: Bool, back: @escaping () -> Void,
         openBlueprint: @escaping (BpBlueprint) -> Void, openPlace: @escaping (String) -> Void, openReference: (() -> Void)? = nil) {
        self.openReference = openReference
        self.index = index; self.name = name; self.filters = filters; self.back = back
        self.openBlueprint = openBlueprint; self.openPlace = openPlace
        _showUses = State(initialValue: initialUses)
    }
    private var places: [BpPlace] { index.filteredOres("", filters).first(where: { $0.name == name })?.places ?? [] }
    var body: some View {
        BpHeader(title: name, subtitle: nil, back: back)
        if let ore = index.ore(name) {
            if let openReference { Button(action: openReference) { BpChip(text: "ORES ›") }.buttonStyle(.plain) }
            BpFacts(rarity: ore.rarity, signatures: ore.signatures, instability: ore.instability, resistance: ore.resistance)
            if let bands = ore.qualityBands, !bands.isEmpty {
                VStack(alignment: .leading) {
                    Text(L("Quality bands")).font(t.font(Q.s)).foregroundStyle(t.dim)
                    ForEach(Array(bands.enumerated()), id: \.offset) { i, q in
                        Text("\(i + 1) · \(BpFormat.number(q)) / 1000").font(t.font(Q.s)).foregroundStyle(t.text)
                        ProgressView(value: q, total: 1000).tint(t.accent)
                    }
                }
            }
        }
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                Button { showUses = false } label: { BpChip(text: (!showUses ? "✓ " : "") + L("Where to mine") + " (\(places.count))", strong: !showUses) }
                Button { showUses = true } label: { BpChip(text: (showUses ? "✓ " : "") + L("Blueprints") + " (\(index.uses(name).count))", strong: showUses) }
            }.buttonStyle(.plain)
        }
        if !showUses {
            BpSectionTitle(title: L("Where to mine"), trailing: L("%ld places", places.count))
            Text(L("Chance: share of this rock type among rocks of the same mining method here. Ore content: all parts in that rock."))
                .font(t.font(Q.s)).foregroundStyle(t.dim)
            if places.isEmpty { Text(L("No mining locations in SCMDB.")).font(t.font(Q.m)).foregroundStyle(t.dim) }
            ForEach(places) { p in placeCard(p) }
        } else {
            BpSectionTitle(title: L("Blueprints using this material"))
            let uses = index.uses(name)
            if uses.isEmpty { Text(L("No blueprints use this material in SCMDB.")).font(t.font(Q.m)).foregroundStyle(t.dim) }
            ForEach(uses) { bp in Button { openBlueprint(bp) } label: { BlueprintCard(bp: bp) }.buttonStyle(.plain) }
        }
    }
    private func placeCard(_ p: BpPlace) -> some View {
        Button { openPlace(p.locationId) } label: {
            BpCard(chevron: true) {
                Text(p.title).font(t.font(Q.m, .semibold)).foregroundStyle(t.text)
                Text(bpLocationType(p.locationType)).font(t.font(Q.s)).foregroundStyle(t.dim)
                if let o = index.page(p.locationId)?.ores.first(where: { $0.name == name }) {
                    ForEach(Array(filters.rocks(o).enumerated()), id: \.offset) { _, r in ReferenceRock(rock: r) }
                }
            }
        }.buttonStyle(.plain)
    }
}

private struct ReferencePlacePage: View {
    @Environment(\.theme) private var t
    let page: BpLocationPage
    let filters: OreFilters
    let back: () -> Void
    let openOre: (String) -> Void
    var body: some View {
        BpHeader(title: page.title, subtitle: bpLocationType(page.locationType), back: back)
        BpSectionTitle(title: L("All ores here"))
        ForEach(page.ores.filter { !filters.rocks($0).isEmpty }, id: \.name) { o in
            Button { openOre(o.name) } label: {
                BpCard(chevron: true) {
                    Text(o.name).font(t.font(Q.m, .semibold)).foregroundStyle(t.text)
                    ForEach(Array(filters.rocks(o).enumerated()), id: \.offset) { _, r in ReferenceRock(rock: r) }
                    Text(L("Where else to find %@", o.name)).font(t.font(Q.s)).foregroundStyle(t.accent)
                }
            }.buttonStyle(.plain)
        }
    }
}

private struct QualityPlanner: View {
    @Environment(\.theme) private var t
    let slots: [BpQualitySlot]
    @State private var qualities: [Int]
    init(slots: [BpQualitySlot]) {
        self.slots = slots
        _qualities = State(initialValue: slots.map { max(500, $0.minimumQuality) })
    }
    @ViewBuilder var body: some View {
        if !slots.isEmpty {
            // A concrete container keeps the planner's ForEach identities inside this row.
            // A ViewBuilder alone flattens them into the page's LazyVStack, where they
            // collide with the ingredient and mission-group offsets below the planner.
            VStack(alignment: .leading, spacing: 10) {
                BpSectionTitle(title: L("Quality planner · Q0–Q1000"))
                Text(L("Per slot, using the first recipe option; presets respect its minimum quality.")).font(t.font(Q.s)).foregroundStyle(t.dim)
                HStack(spacing: 6) {
                    ForEach([500, 750, 1000], id: \.self) { q in
                        let on = slots.indices.allSatisfy { qualities[$0] == max(q, slots[$0].minimumQuality) }
                        Button { qualities = slots.map { max(q, $0.minimumQuality) } } label: { BpChip(text: (on ? "✓ " : "") + "Q\(q)", strong: on) }.buttonStyle(.plain)
                    }
                }
                ForEach(Array(slots.enumerated()), id: \.offset) { i, slot in
                    Text("\(slot.name) · Q\(qualities[i]) · min Q\(slot.minimumQuality)").font(t.font(Q.s)).foregroundStyle(t.text)
                    if slot.minimumQuality < 1000 {
                        Slider(value: Binding(get: { Double(qualities[i]) }, set: { qualities[i] = max(slot.minimumQuality, min(1000, Int($0))) }),
                            in: Double(slot.minimumQuality)...1000, step: 1).tint(t.accent)
                    }
                }
                BpSectionTitle(title: L("Finished item · stat changes"))
                let effects = BpQuality.effects(slots, qualities: qualities)
                ForEach(Array(effects.enumerated()), id: \.offset) { _, e in
                    Text("\(e.name) · \(e.text)").font(t.font(Q.m)).foregroundStyle(t.text)
                }
                if effects.isEmpty { Text(L("SCMDB lists no quality modifiers for this recipe.")).font(t.font(Q.s)).foregroundStyle(t.dim) }
            }
        }
    }
}


private struct OreFilterControls: View {
    @Environment(\.theme) private var t
    let index: BpIndex
    @Binding var filters: OreFilters
    let clearQuery: () -> Void
    @State private var expanded = UserDefaults.standard.bool(forKey: "refFilters")
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Button { expanded.toggle() } label: { BpChip(text: (expanded ? "✓ " : "") + L("Filters"), strong: expanded) }.buttonStyle(.plain)
            if expanded {
                choices(L("System"), [BpIndex.all] + Set(index.locationPages.compactMap(\.system)).sorted(), $filters.system) { $0 == BpIndex.all ? L("All") : $0 }
                choices(L("Location type"), [BpIndex.all] + Set(index.locationPages.compactMap(\.locationType)).sorted(), $filters.locationType) { $0 == BpIndex.all ? L("All") : bpLocationType($0) }
                choices(L("Rarity"), [BpIndex.all] + oreRarities.filter { r in index.ores.values.contains { $0.rarity == r } }, $filters.rarity) { $0 == BpIndex.all ? L("All") : $0 }
                Text((filters.chance > 0 ? "✓ " : "") + L("Minimum rock chance") + " \(Int(filters.chance))%").font(t.font(Q.s)).foregroundStyle(t.text)
                Slider(value: $filters.chance, in: 0...100, step: 1)
                Text((filters.content > 0 ? "✓ " : "") + L("Minimum ore content (lower bound)") + " \(Int(filters.content))%").font(t.font(Q.s)).foregroundStyle(t.text)
                Slider(value: $filters.content, in: 0...100, step: 1)
                Button { filters.refinery.toggle() } label: { BpChip(text: (filters.refinery ? "✓ " : "") + L("Only systems with a refinery"), strong: filters.refinery) }.buttonStyle(.plain)
                Button { filters = OreFilters(); clearQuery() } label: { BpChip(text: L("Reset filters")) }.buttonStyle(.plain)
            }
            choices(L("Sort"), ["name", "chance", "content", "rarity", "places"], $filters.sort) {
                switch $0 { case "chance": return L("Chance"); case "content": return L("Ore content"); case "rarity": return L("Rarity"); case "places": return L("Place count"); default: return L("Name") }
            }
        }
    }
    private func choices(_ title: String, _ values: [String], _ selection: Binding<String>, label: @escaping (String) -> String) -> some View {
        VStack(alignment: .leading) {
            Text(title).font(t.font(Q.s)).foregroundStyle(t.dim)
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(values, id: \.self) { id in
                        Button { selection.wrappedValue = id } label: { BpChip(text: (selection.wrappedValue == id ? "✓ " : "") + label(id), strong: selection.wrappedValue == id) }.buttonStyle(.plain)
                    }
                }
            }
        }
    }
}
