import CoreImage
import CoreText
import SwiftUI
import UIKit

@main
struct SCSignatureApp: App {
    init() {
        // bundled OFL fonts used by cockpit-derived themes
        for url in Bundle.main.urls(forResourcesWithExtension: "ttf", subdirectory: nil) ?? [] {
            CTFontManagerRegisterFontsForURL(url as CFURL, .process, nil)
        }
    }

    var body: some Scene {
        WindowGroup { RootView() }
    }
}
struct ShipTabAvailability: Equatable {
    let onFoot: Bool

    init(context: String?) {
        onFoot = ["on_foot", "eva", "dead", "downed"].contains(context ?? "")
    }

    func includes(_ tab: String) -> Bool {
        switch tab {
        case "ship", "scanner", "body", "blueprints", "ores": return true
        default: return false
        }
    }

    func selection(_ tab: String) -> String {
        includes(tab) ? tab : (onFoot ? "body" : "ship")
    }
}

struct RootView: View {
    @State private var link = Link()
    @AppStorage("demo") private var demoEnabled = false
    @AppStorage("tab") private var tab = "ship"
    @State private var shipPage = "overview"
    @State private var shipEdge = 0
    @State private var blueprintSeed: String?
    @State private var blueprintQuery = ""
    @State private var referenceSequence = 0
    @AppStorage("themeOverride") private var themeOverride = "auto"
    /// Same persisted VisualStyle id and default (`flight`) as Android AppState.
    @AppStorage("visualStyle") private var visualStyle = VisualStyle.flight.rawValue
    @AppStorage("masterCautionEnabled") private var masterCautionEnabled = true
    @AppStorage("masterCautionBlinking") private var masterCautionBlinking = true
    @AppStorage("masterCautionColor") private var masterCautionColor = "red"
    /// English is the default on every device.
    @AppStorage(Lang.storageKey) private var language = "en"
    /// Screenshot/test aids: `-openSettings` or `-openPairing` opens the requested connection screen.
    @State private var showSettings = ProcessInfo.processInfo.arguments.contains("-openSettings")
    @State private var showPairing = ProcessInfo.processInfo.arguments.contains("-openPairing")
    @State private var showAbout = false
    @StateObject private var auto = AutoSwitch()
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.horizontalSizeClass) private var sizeClass

    /// Out of every seat: use the neutral theme and show ON FOOT in the header.
    private var onFoot: Bool { ["on_foot", "eva", "dead", "downed"].contains(link.telemetry?.context ?? "") }

    private var actorStatus: String {
        switch link.telemetry?.context {
        case "eva": return L("EVA")
        case "dead": return L("DEAD")
        case "downed": return L("DOWNED")
        default: return L("ON FOOT")
        }
    }

    private var libraryPCChannel: String? {
        switch link.phase {
        case .connected, .demo: return (link.activeChannel ?? link.telemetry?.channel)?.channel
        default: return nil
        }
    }

    private var availability: ShipTabAvailability {
        ShipTabAvailability(context: link.navigation.context)
    }

    private var pageSelection: Binding<String> {
        Binding(get: { availability.selection(tab) }, set: { next in
            guard availability.includes(tab), availability.includes(next), next != tab else { return }
            tab = next
        })
    }

    private var theme: Theme {
        let style = VisualStyle(rawValue: visualStyle) ?? .flight
        if themeOverride != "auto", let t = Theme.byID(themeOverride) { return t.applying(style: style) }
        if onFoot { return Theme.forVehicle(manufacturer: nil, className: nil).applying(style: style) }
        let v = link.telemetry?.vehicle
        if let id = v?.theme, let t = Theme.byID(id) { return t.applying(style: style) }
        return Theme.forVehicle(manufacturer: v?.manufacturerName ?? v?.manufacturer, className: v?.className).applying(style: style)
    }

    var body: some View {
        let t = theme
        GeometryReader { geo in
        VStack(spacing: 0) {
            header(t)
            // A full-width connection line exists only for a problem; the one status
            // pill in the header carries healthy and demo status, as on Android.
            LinkBanner(link: link, onlyProblems: true) { showPairing = true }
            GameStrip(link: link)
            TabView(selection: pageSelection) {
                page { shipDashboard() }.id(shipEdge).tag("ship")
                page { ScannerView(link: link, scan: link.scan, history: link.history, telemetry: link.telemetry,
                                   onMiningReference: { ore in blueprintQuery = ore; referenceSequence += 1; tab = "ores" }) }.tag("scanner")
                page { BodyDashboardView(telemetry: link.telemetry, link: link) }.tag("body")
                // scrolls by itself: every page of the chain keeps its own position for Back
                BlueprintsView(seedQuery: "", padding: geoPadding, pcChannel: libraryPCChannel,
                    seedBlueprint: blueprintSeed, onBlueprintConsumed: { blueprintSeed = nil },
                    onOpenOre: { blueprintQuery = $0; referenceSequence += 1; tab = "ores" }).tag("blueprints")
                BlueprintsView(seedQuery: blueprintQuery, seedSequence: referenceSequence, padding: geoPadding, onSeedConsumed: { blueprintQuery = "" }, oresTab: true,
                    pcChannel: libraryPCChannel,
                    onOpenBlueprint: { blueprintSeed = $0; tab = "blueprints" }).tag("ores")
            }
            .tabViewStyle(.page(indexDisplayMode: .never))
            footer(t)
        }
        .environment(\.horizontalSizeClass, geo.size.width < 950 ? .compact : .regular)
        .environment(\.pageWidth, geo.size.width)
        .environment(\.pageHeight, geo.size.height)
        }
        .environment(\.missionBlueprint, $blueprintSeed)
        .onChange(of: blueprintSeed) { _, seed in if seed != nil { tab = "blueprints" } }
        .environment(\.locale, Locale(identifier: Lang.code))
        .id(language)
        .background(t.bg.ignoresSafeArea())
        .tint(t.accent)
        .environment(\.theme, t)
        .preferredColorScheme(.dark)
        .statusBarHidden(true)
        .animation(.easeInOut(duration: 0.25), value: t.id)
        .sheet(isPresented: $showSettings) {
            SettingsView(link: link).environment(\.theme, t).overlay { cautionOverlay }
        }
        .sheet(isPresented: $showPairing) {
            PairingView(link: link).environment(\.theme, t).overlay { cautionOverlay }
        }
        .sheet(isPresented: $showAbout) {
            AboutView().environment(\.theme, t).overlay { cautionOverlay }
        }
        .overlay {
            cautionOverlay
        }
        .onChange(of: demoEnabled) { _, _ in link.restart() }
        .onAppear {
            UIApplication.shared.isIdleTimerDisabled = true  // the screen stays on while the app is open
            let defaults = UserDefaults.standard
            if defaults.bool(forKey: "demoTour") { tab = "ship" }
            else if defaults.bool(forKey: "demoShot") {
                switch defaults.string(forKey: "liveShot") {
                case "ifcs": shipPage = "systems"
                case "weapon", "turret": shipPage = "weapons"
                case "data": shipPage = "data"
                default: break
                }
                shipEdge += 1
                let requested = defaults.string(forKey: "tab") ?? "scanner"
                tab = ["ship", "scanner", "body", "blueprints", "ores"].contains(requested) ? requested : "scanner"
            }
            link.start()
            if ProcessInfo.processInfo.arguments.contains("-reversePairing") { link.connectPC() }
        }
        // the PC decides the screen (one source for iPad, iPhone and Android); the app only follows it
        .onChange(of: auto.resumeSequence) { _, _ in
            if let target = link.navigation.previousTab { followMode(target) }
        }
        .onChange(of: link.modeSeq) { _, _ in
            guard let target = link.modeTab,
                  FlightNavigation.follows(target, previous: link.routePrevious, auto: auto.active) else { return }
            followMode(target)
        }
        .onChange(of: availability, initial: true) { _, current in
            guard link.navigation.receivedTelemetry && link.navigation.receivedMode else { return }
            let next = current.selection(tab)
            if next != tab { tab = next }
        }
        .onChange(of: scenePhase) { _, phase in
            UIApplication.shared.isIdleTimerDisabled = phase == .active
            #if DEBUG
            if UserDefaults.standard.string(forKey: "snapshotDir") != nil { return }
            #endif
            link.appActive(phase == .active)
        }
    }

    private func followMode(_ target: String) {
        // Mode can arrive before telemetry for the new seat.
        if target == "ship" {
            shipPage = link.navigation.shipPage
            shipEdge += 1
        }
        if target != tab {
            withAnimation(.easeOut(duration: 0.12)) { tab = target }
        }
    }

    private var cautionOverlay: some View {
        TimelineView(.periodic(from: .now, by: 1)) { timeline in
            let fresh = link.phase == .demo || (link.isConnected
                && link.lastTelemetry.map { timeline.date.timeIntervalSince($0) <= 6 } == true
                && link.telemetry?.isStale("vehicle") == false)
            MasterCautionOverlay(annunciators: fresh ? link.telemetry?.vehicle?.annunciators : nil,
                             enabled: masterCautionEnabled, blinkingEnabled: masterCautionBlinking,
                             colorStyle: masterCautionColor, shipAccent: theme.accent)
        }
    }

    private func page<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        ScrollView {
            content().padding(.horizontal, geoPadding).padding(.vertical, 12)
        }
    }

    private var geoPadding: CGFloat { sizeClass == .compact ? 14 : 28 }

    /// One dashboard for ships, vehicles and sparse telemetry — matching Android's compact overview.
    private func shipDashboard() -> some View {
        Group {
            let game = link.telemetry?.frames?.game
            if link.telemetry?.status != "unauthenticated",
               link.telemetry?.vehicle != nil || (game?.phase != "LOADING" && game?.phase != "MENU") {
                ShipDashboardView(telemetry: link.telemetry, history: link.history, link: link, page: shipPage)
            }
        }
    }

    private func header(_ t: Theme) -> some View {
        let v = link.telemetry?.vehicle
        return HeaderBar(tab: $tab, status: link.phase.text, phase: link.phase, telemetryStatus: link.telemetry?.status,
                         onSettings: { showSettings = true }, onAbout: { showAbout = true },
                         auto: auto,
                         ship: onFoot ? actorStatus : (v?.displayName ?? v?.name),
                         maker: onFoot ? nil : v?.manufacturerName, modeText: nil,
                         lastMessage: link.lastMessage, availability: availability, onFoot: onFoot,
                         balance: onFoot ? link.telemetry?.frames?.actor?.state?.uecBalance.map { QFmt.thousands(Double($0)) } : nil,
                         channel: link.activeChannel ?? link.telemetry?.channel)
    }

    private func footer(_ t: Theme) -> some View {
        FooterBar(last: link.lastMessage, demo: link.phase == .demo)
    }
}

/// Always-visible connection line: words plus a distinct icon shape per state (never colour alone).
struct LinkBanner: View {
    @Environment(\.theme) private var t
    let link: Link
    /// V3: the header shows "LINK OK · n s"; the big line appears only when something is wrong.
    var onlyProblems = false
    /// Owner 25.11 (0.5.2 on Android): while there is no link, the home screen itself offers pairing.
    var onPair: (() -> Void)? = nil

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { ctx in
            let (icon, text, warn) = state(now: ctx.date)
            if !onlyProblems || warn {
            HStack(spacing: 12) {
                Image(systemName: icon).font(.system(size: 15, weight: .semibold))
                Text(text).font(t.font(15, .semibold)).lineLimit(2).minimumScaleFactor(0.7)
                Spacer(minLength: 0)
                if let onPair, showPair {
                    Button(action: onPair) {
                        Text(L("Pair with the PC").uppercased()).font(t.font(15, .bold)).tracking(1.4).lineLimit(1)
                            .foregroundStyle(t.bg).padding(.horizontal, 18).padding(.vertical, 12)
                            .frame(minHeight: 48).background(t.accent, in: RoundedRectangle(cornerRadius: 8))
                    }.buttonStyle(.plain)
                }
            }
            .foregroundStyle(warn ? t.caution : t.text)
            .padding(.horizontal, 18).padding(.vertical, 5)
            .background(warn ? t.caution.opacity(0.12) : t.panel)
            .overlay(alignment: .bottom) { Rectangle().fill(t.line).frame(height: t.lineWidth) }
            }
        }
    }

    private var showPair: Bool {
        switch link.phase { case .connected, .demo: return false; default: return !link.pairingPending }
    }

    private func state(now: Date) -> (String, String, Bool) {
        let age = link.lastMessage.map { max(0, Int(now.timeIntervalSince($0))) }
        if !link.phase.stopsRetrying, link.phase != .demo, let age, age <= 6 {
            return ("checkmark.circle.fill", L("Connected · data %ld s ago", age), false)
        }
        switch link.phase {
        case .connected(let name):
            if let age, age <= 6 {
                return ("checkmark.circle.fill", L("Connected to %@ · data %ld s ago", name, age), false)
            }
            return ("exclamationmark.triangle.fill",
                    age.map { L("PC stopped sending · last data %ld s ago — is the PC client still running?", $0) }
                        ?? L("PC stopped sending — is the PC client still running?"), true)
        case .needsPairing(let why):
            // With the home-screen pair button there is nothing to explain (as on Android 0.5.2).
            if onPair != nil && !link.hasPairing { return ("lock.fill", L("Not paired with a PC"), true) }
            return ("lock.fill", why, true)
        case .demo:
            return ("play.rectangle", L("Demo data — not connected to a PC"), false)
        case .connecting(let name):
            return ("arrow.triangle.2.circlepath", L("Connecting to %@…", name), false)
        case .idle, .searching, .failed:
            if link.pairingPending { return ("magnifyingglass", L("Connecting to the PC… (up to 20 s)"), false) }
            let pinHint = (link.hasPairing || onPair != nil) ? "" : L(" · pair with the PC (gear button)")
            return ("magnifyingglass",
                    L("Searching for PC… (check: same Wi-Fi, “Tablet” button on the PC, firewall)") + pinHint, true)
        }
    }
}

struct HeaderBar: View {
    @Environment(\.theme) private var t
    @Binding var tab: String
    let status: String
    var phase: Link.Phase = .idle
    let telemetryStatus: String?
    @Environment(\.horizontalSizeClass) private var sizeClass
    var onSettings: () -> Void = {}
    var onAbout: () -> Void = {}
    var auto: AutoSwitch? = nil
    var ship: String? = nil
    var maker: String? = nil
    var modeText: String? = nil
    var lastMessage: Date? = nil
    var availability = ShipTabAvailability(context: nil)
    /// The ship overview stays in the navigation while the pilot is on foot.
    var onFoot = false
    /// Android Root.statusBlock(showBalance): only body contexts place this beneath LINK.
    var balance: String? = nil
    /// PC-selected LIVE/PTU channel, displayed beside the connection state as on Android.
    var channel: ChannelInfo? = nil
    @State private var notHere: String?

    private func unavailable(_ id: String) -> Bool {
        onFoot && id == "ship"
    }

    /// (title in the interface language, tab id)
    static var tabs: [(String, String)] { [(L("Ship"), "ship"), (L("Scanner"), "scanner"), (L("Body"), "body"), (L("Blueprints"), "blueprints"), ("ORES", "ores")] }

    var body: some View {
        let visible = Self.tabs.filter { availability.includes($0.1) }
        VStack(spacing: 6) {
            HStack(spacing: 10) {
                HStack(spacing: 9) {
                    CommunityBadge(height: sizeClass == .compact ? 32 : 40)
                    // phones: the badge alone (as Android's compact header) so the ship name is not cut
                    if sizeClass != .compact { VStack(alignment: .leading, spacing: 1) {
                        Text("SC SIGNATURE").font(t.font(sizeClass == .compact ? 14 : 15, .bold)).tracking(2.2).lineLimit(1)
                        Text("COMMUNITY TELEMETRY").font(t.font(9, .semibold)).tracking(1.3).foregroundStyle(t.dim).lineLimit(1)
                    } }
                }
                Rectangle().fill(t.line).frame(width: 1, height: sizeClass == .compact ? 24 : 30)
                if t.id != "default" {
                    ManufacturerMark(height: sizeClass == .compact ? 23 : 30)
                        .frame(maxWidth: sizeClass == .compact ? 70 : 100)
                }
                if let ship {
                    Text(ship.uppercased()).font(t.font(16, .bold, heading: true)).tracking(1)
                        .lineLimit(1).minimumScaleFactor(0.75)
                }
                if sizeClass != .compact, let modeText {
                    Text(modeText + " · " + L("from screen")).font(t.font(13)).foregroundStyle(t.dim)
                }
                if let channel {
                    Text(channel.shortLabel).font(t.font(10, .semibold)).tracking(1.1).foregroundStyle(t.dim)
                        .lineLimit(1).accessibilityLabel(L("Game channel") + ": " + channel.shortLabel)
                }
                Spacer(minLength: 0)
                Button(action: onSettings) { Image(systemName: "gearshape.fill").frame(width: 34, height: 34).background(t.bg, in: RoundedRectangle(cornerRadius: 7)).overlay(RoundedRectangle(cornerRadius: 7).stroke(t.line)) }
                    .buttonStyle(.plain).accessibilityLabel(L("Settings")).accessibilityIdentifier("open.settings")
                Button(action: onAbout) { Image(systemName: "info.circle.fill").frame(width: 34, height: 34).background(t.bg, in: RoundedRectangle(cornerRadius: 7)).overlay(RoundedRectangle(cornerRadius: 7).stroke(t.line)) }
                    .buttonStyle(.plain).accessibilityLabel(L("About"))
                if sizeClass != .compact { statusBlock }
            }
            // Android navigationStrip: tabs scroll, AUTO chip at the right of the same row.
            HStack(spacing: 8) {
                ScrollViewReader { reader in
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: sizeClass == .compact ? 9 : 24) {
                            ForEach(visible, id: \.1) { item in tabButton(item.0, item.1).id(item.1) }
                        }
                    }
                    .onChange(of: tab, initial: true) { _, next in reader.scrollTo(next, anchor: .center) }
                }
                if let auto { AutoChip(auto: auto, compact: sizeClass == .compact) }
            }
            if sizeClass == .compact { HStack { Spacer(minLength: 0); statusBlock } }
        }
        .font(.system(size: 19)).tint(t.accent).foregroundStyle(t.text)
        .padding(.horizontal, sizeClass == .compact ? 14 : 20).padding(.vertical, 6)
        .background(t.panel)
        .overlay(alignment: .bottom) { Rectangle().fill(t.line).frame(height: t.lineWidth) }
    }

    /// Android `linkWord`: one short word per link state; the problem states are drawn as cautions.
    private func linkWord(age: Int?) -> (String, Bool) {
        switch phase {
        case .connected: return (age ?? 99) <= 6 ? (L("LINK OK · %ld s", age ?? 0), false) : (L("PC STOPPED SENDING"), true)
        case .demo: return (L("DEMO DATA"), false)
        case .needsPairing: return (L("NOT PAIRED"), true)
        case .connecting: return (L("CONNECTING"), false)
        default: return (L("NO LINK"), true)
        }
    }

    private var statusPill: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            let age = lastMessage.map { max(0, Int(context.date.timeIntervalSince($0))) }
            let (word, warn) = linkWord(age: age)
            Label(word, systemImage: warn ? "exclamationmark.triangle" : "checkmark")
                .font(t.font(12, .semibold)).tracking(1).foregroundStyle(warn ? t.caution : t.text)
                .lineLimit(1)
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(t.bg, in: RoundedRectangle(cornerRadius: 7))
                .overlay(RoundedRectangle(cornerRadius: 7).stroke(warn ? t.caution.opacity(0.65) : t.line))
        }
    }

    private var statusBlock: some View {
        VStack(alignment: .trailing, spacing: 2) {
            statusPill
            if onFoot, let balance {
                Text(balance).font(t.font(sizeClass == .compact ? 11 : 16, .semibold)).tracking(1.2)
                    .foregroundStyle(t.accent).padding(.trailing, 3).accessibilityLabel(L("Balance"))
            }
        }
    }

    private func tabButton(_ title: String, _ id: String) -> some View {
        let off = unavailable(id)
        return Button {
            if off {
                withAnimation { notHere = id }
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.6) { if notHere == id { withAnimation { notHere = nil } } }
                return
            }
            withAnimation(.easeInOut(duration: 0.2)) { tab = id }
        } label: {
            VStack(spacing: 4) {
                Text((sizeClass == .compact && id == "blueprints" ? "BP" : sizeClass == .compact && id == "scanner" ? "SCAN" : title).uppercased())
                    .font(t.font(sizeClass == .compact ? 11 : 16, tab == id ? .bold : .regular, heading: true)).tracking(sizeClass == .compact ? 0.4 : 2.2)
                    .strikethrough(off)
                    .foregroundStyle(tab == id ? t.text : t.dim)
                    .opacity(off ? 0.45 : 1)
                // selected tab: a solid bar under it (shape, not only colour)
                Rectangle().fill(tab == id ? t.accent : .clear).frame(height: 3)
            }
            .fixedSize()
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("tab." + id)
        .accessibilityAddTraits(tab == id ? .isSelected : [])
        // a tap on a tab this ship cannot use: a short note under it, the bar does not move
        .overlay(alignment: .bottom) {
            if notHere == id {
                Text(onFoot ? L("On foot") : L("Not on this ship")).font(t.font(13)).foregroundStyle(t.text)
                    .padding(.horizontal, 8).padding(.vertical, 3)
                    .background(t.panel.opacity(0.97), in: RoundedRectangle(cornerRadius: 4))
                    .overlay(RoundedRectangle(cornerRadius: 4).stroke(t.line, lineWidth: 1))
                    .fixedSize().offset(y: 30).transition(.opacity)
            }
        }
        .zIndex(notHere == id ? 1 : 0)
    }
}

struct FooterBar: View {
    @Environment(\.theme) private var t
    @Environment(\.horizontalSizeClass) private var sizeClass
    let last: Date?
    var demo = false

    var body: some View {
        // The community logo and the trademark notice (>= 10 pt) are required together by the Fankit terms.
        let notice = Text(Legal.trademarks).font(.system(size: 11)).foregroundStyle(t.text)
            .fixedSize(horizontal: false, vertical: true)
        Group {
            if sizeClass == .compact {
                VStack(alignment: .leading, spacing: 6) {
                    HStack { CommunityBadge(height: 48); Spacer(); updated; demoMark }
                    notice
                }
            } else {
                HStack(alignment: .center, spacing: 12) {
                    CommunityBadge(height: 48)
                    notice
                    Spacer(minLength: 8)
                    updated
                    demoMark
                }
            }
        }
        .padding(.horizontal, 24).padding(.bottom, 8).padding(.top, 4)
    }

    @ViewBuilder private var updated: some View {
        if let last {
            Text(L("updated %@", Fmt.clock(last, seconds: true)))
                .font(t.font(11)).monospacedDigit().foregroundStyle(t.dim)
        }
    }

    @ViewBuilder private var demoMark: some View {
        if demo {
            Text("DEMO").font(t.font(11, .bold)).tracking(1.4).foregroundStyle(t.accent)
        }
    }
}

/// The same pairing controls live on the focused home-sheet and in Settings.  There is no direction,
/// comparison code or "sent" state here: the transport chooses a route and reports success after PC data arrives.
struct PairingView: View {
    @Environment(\.theme) private var t
    @Environment(\.dismiss) private var dismiss
    let link: Link

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                Section(L("Pair with the PC")) { PairingBlock(link: link, focusCode: true) }
                    .listRowBackground(t.panel)
                }
                .padding(20)
            }
            .scrollContentBackground(.hidden).background(t.bg).tint(t.accent)
            .navigationTitle(L("Pairing"))
            .toolbar { Button(L("Done")) { dismiss() } }
        }
        .preferredColorScheme(.dark)
    }
}

struct PairingBlock: View {
    let link: Link
    var focusCode = false
    @FocusState private var codeFocused: Bool

    private var code: Binding<String> { .init(get: { link.codeDraft }, set: { link.updateCodeDraft($0) }) }
    private var address: Binding<String> { .init(get: { link.addressDraft }, set: { link.updateAddressDraft($0) }) }
    private var validCode: Bool { Pairing.normalize(link.codeDraft) != nil }

    var body: some View {
        Text(L("On the PC: Settings → Connection → “Pair a new device…”. Enter the code shown there."))
            .font(.footnote).foregroundStyle(.secondary)
        TextField(L("Code from the PC (XXXX-XXXX)"), text: code)
            .textInputAutocapitalization(.characters).autocorrectionDisabled()
            .focused($codeFocused)
            .onAppear { if focusCode { DispatchQueue.main.async { codeFocused = true } } }

        if link.pcNotFound || !link.addressDraft.isEmpty {
            TextField(L("PC address from the PC’s Pairing window"), text: address)
                .textInputAutocapitalization(.never).autocorrectionDisabled()
            Text(L("For example 192.168.1.20:8765")).font(.footnote).foregroundStyle(.secondary)
        }

        Text(L("If the PC and the phone are on different networks, connect the phone to the PC with a cable and turn on USB tethering on the phone (better turn off mobile data while playing, so the game does not go through the phone)."))
            .font(.footnote).foregroundStyle(.secondary)

        if link.found.count > 1 && link.addressDraft.isEmpty {
            ForEach(link.found) { pc in
                Button(L("Pair with %@", pc.name)) { link.pair(code: link.codeDraft, with: pc) }
                    .disabled(!validCode || link.pairingPending)
            }
        } else {
            let title: String = {
                if !link.addressDraft.isEmpty { return L("Pair with %@", link.addressDraft) }
                if let pc = link.found.first { return L("Pair with %@", pc.name) }
                return L("Pair")
            }()
            Button(title) { link.pair(code: link.codeDraft, address: link.addressDraft) }
                .disabled(!validCode || link.pairingPending)
        }

        if link.pairingPending {
            outcome(icon: "magnifyingglass", text: L("Connecting to the PC… (up to 20 s)"), color: .secondary)
        } else if let result = link.pairOutcome {
            outcome(icon: result.ok ? "checkmark.circle.fill" : "lock.fill", text: result.text,
                    color: result.ok ? .green : .orange)
        }
    }

    private func outcome(icon: String, text: String, color: Color) -> some View {
        Label { Text(text).font(.footnote) } icon: { Image(systemName: icon) }
            .foregroundStyle(color)
    }
}

struct SettingsView: View {
    @AppStorage("showActivity") private var showActivity = true
    @Environment(\.theme) private var t
    @Environment(\.dismiss) private var dismiss
    let link: Link
    @AppStorage("instrumentLayout") private var instrumentLayout = "ribbons"
    @AppStorage("demo") private var demo = false
    @AppStorage("themeOverride") private var themeOverride = "auto"
    @AppStorage("visualStyle") private var visualStyle = VisualStyle.flight.rawValue
    @AppStorage("scannerLayout") private var scannerLayout = "a"
    @AppStorage(Lang.storageKey) private var language = "en"
    @AppStorage("masterCautionEnabled") private var masterCautionEnabled = true
    @AppStorage("masterCautionBlinking") private var masterCautionBlinking = true
    @AppStorage("masterCautionColor") private var masterCautionColor = "red"

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    CockpitSection(title: L("Connection")) {
                        LabeledContent(L("Local connection"), value: link.phase.text)
                        PairingBlock(link: link)
                        ForEach(link.paired) { p in
                            HStack { VStack(alignment: .leading) { Text(p.name); Text(L("PC id %@", Pairing.shortID(p.fp))).font(t.font(11)).foregroundStyle(t.dim) }; Spacer(); Button(L("Forget"), role: .destructive) { link.forget(p) } }
                        }
                        ForEach(link.found) { f in Button(L("Connect to %@", f.name)) { link.connect(name: f.name, endpoint: f.endpoint); dismiss() } }
                        Toggle(L("Demo data (no PC)"), isOn: $demo)
                        Button(L("Reconnect")) { link.restart(); dismiss() }
                    }
                    if !link.availableChannels.isEmpty {
                        CockpitSection(title: L("Game channel")) {
                            Text(L("Choose the PC game channel. This changes a PC setting; it never sends game input."))
                                .font(t.font(12)).foregroundStyle(t.dim)
                            ForEach(link.availableChannels, id: \.channel) { channel in
                                let selected = link.activeChannel?.channel == channel.channel
                                Button { if let id = channel.channel { link.setChannel(id) } } label: {
                                    HStack {
                                        Text(channel.shortLabel).font(t.font(14, selected ? .bold : .regular))
                                        Spacer()
                                        if selected { Image(systemName: "checkmark") }
                                    }
                                    .foregroundStyle(selected ? t.accent : t.text)
                                }.buttonStyle(.plain)
                            }
                        }
                    }
                    CockpitSection(title: L("Language")) { HStack(spacing: 5) { ForEach(Lang.supported, id: \.self) { languageChoice($0, Lang.displayName($0)) } } }
                    CockpitSection(title: L("Activity")) {
                        Toggle(L("Show activity on BODY"), isOn: $showActivity)
                    }
                    CockpitSection(title: L("Warning frame")) {
                        Toggle(L("Warning frame"), isOn: $masterCautionEnabled)
                        Toggle(L("Blinking"), isOn: $masterCautionBlinking).disabled(!masterCautionEnabled)
                        Picker(L("Frame colour"), selection: $masterCautionColor) { Text(L("Red (default)")).tag("red"); Text(L("Yellow and black")).tag("yellow_black"); Text(L("White")).tag("white"); Text(L("Turquoise")).tag("turquoise"); Text(L("Ship colour")).tag("ship") }.pickerStyle(.menu)
                    }
                    CockpitSection(title: L("Ship instruments")) { Picker(L("Ship instruments"), selection: $instrumentLayout) { Text(L("Ribbons")).tag("ribbons"); Text(L("Circular instruments")).tag("circular"); Text(L("Dense")).tag("dense") }.pickerStyle(.segmented) }
                    CockpitSection(title: L("Visual style")) {
                        Picker(L("Visual style"), selection: $visualStyle) {
                            ForEach(VisualStyle.allCases) { style in Text(L(style.label)).tag(style.rawValue) }
                        }.pickerStyle(.menu)
                    }
                    CockpitSection(title: L("Scanner layout")) { Picker(L("Scanner layout"), selection: $scannerLayout) { Text(L("Classic")).tag("classic"); Text(L("A — one centred card")).tag("a"); Text(L("B — number and answer side by side")).tag("b") }.pickerStyle(.segmented) }
                    CockpitSection(title: L("Theme")) { Picker(L("Theme"), selection: $themeOverride) { Text(L("Automatic — by the ship's manufacturer")).tag("auto"); ForEach(Theme.all) { Text($0.name).tag($0.id) } }.pickerStyle(.menu) }
                }.padding(20)
            }
            .safeAreaInset(edge: .bottom, spacing: 0) { FooterBar(last: nil).background(t.bg) }
            .toolbarBackground(t.bg, for: .navigationBar)
            .background(t.bg).tint(t.accent)
            .navigationTitle(L("Settings"))
            .toolbar { Button(L("Done")) { link.settingsClosed(); dismiss() } }
        }
        .preferredColorScheme(.dark)
    }
    private func languageChoice(_ code: String, _ name: String) -> some View {
        let selected = language == code
        return Button { language = code } label: {
            Text(verbatim: name).font(t.font(14, selected ? .bold : .regular))
                .lineLimit(1).minimumScaleFactor(0.7)
                .frame(maxWidth: .infinity, minHeight: 44)
                .foregroundStyle(selected ? t.bg : t.text)
                .background(ThemedFrame(corner: t.corner).fill(selected ? t.accent : t.panel))
                .overlay(ThemedFrame(corner: t.corner).stroke(t.line))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("language." + code)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

}

private extension VisualStyle {
    var label: String {
        switch self {
        case .flight: return "Flight"
        case .tactical: return "Tactical"
        case .industrial: return "Industrial"
        case .glass: return "Glass"
        case .manufacturer: return "Manufacturer"
        }
    }
}

private struct CockpitSection<Content: View>: View {
    @Environment(\.theme) private var t
    let title: String
    @ViewBuilder let content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(t.label(title)).font(t.font(12, .semibold)).tracking(t.tracking).foregroundStyle(t.dim)
            content
        }
        .padding(t.spacing)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ThemedFrame(corner: t.corner).fill(t.panel))
        .overlay(ThemedFrame(corner: t.corner).stroke(t.line, lineWidth: t.lineWidth))
    }
}

struct AboutView: View {
    @Environment(\.theme) private var t
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    CommunityBadge(height: 96)
                    Text(Legal.trademarks).font(.system(size: 14)).foregroundStyle(t.text)
                    Text("SC Signature").font(t.font(32, heading: true))
                    Text(L("Shows what a scanner signature means, live ship and on-foot telemetry, and your one-tap controls. Each tap requests one game action, only when you allow control on the PC."))
                        .font(t.font(16))
                    Group {
                        Text(L("Privacy")).font(t.font(18, heading: true))
                        Text(Legal.privacy).font(.system(size: 14)).foregroundStyle(.secondary)
                        Text(L("Security")).font(t.font(18, heading: true))
                        Text(Legal.security).font(.system(size: 14)).foregroundStyle(.secondary)
                        Text(L("The game and its rules")).font(t.font(18, heading: true))
                        Text(Legal.gameRules).font(.system(size: 14)).foregroundStyle(.secondary)
                    }
                    Text(Legal.disclaimer).font(.system(size: 14)).foregroundStyle(.secondary)
                    Text(Legal.terms).font(.system(size: 14)).foregroundStyle(.secondary)
                    if Fankit.shared.isPresent {
                        Text(L("Logos and holoviewer models: RSI Fankit."))
                            .font(.system(size: 14)).foregroundStyle(.secondary)
                    }
                    Text("Data: SCMDB (scmdb.net)")
                        .font(.system(size: 14)).foregroundStyle(.secondary)
                    Text("Signature values: open community references listed in README.md.")
                        .font(t.font(14)).foregroundStyle(.secondary)
                    Text(L("Signature table: community data for Star Citizen Alpha 4.10 (see README for sources)."))
                        .font(t.font(14)).foregroundStyle(.secondary)
                    if !Fankit.shared.isPresent {
                        Text(L("Fankit assets are not built into this copy — names are shown as text."))
                            .font(.system(size: 14)).foregroundStyle(.secondary)
                    }
                    Text(L("Version %@", Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"))
                        .font(t.font(13)).foregroundStyle(.secondary)
                }
                .padding(28)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .background(t.bg).foregroundStyle(t.text).tint(t.accent)
            .navigationTitle(L("About & privacy"))
            .toolbar { Button(L("Done")) { dismiss() } }
        }
        .preferredColorScheme(.dark)
    }
}


final class AutoSwitch: ObservableObject {
    @Published private(set) var active: Bool
    @Published private(set) var resumeSequence = 0
    private let defaults: UserDefaults
    private static let key = "autoRouteEnabled"

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        active = defaults.object(forKey: Self.key) as? Bool ?? true
    }

    func setEnabled(_ enabled: Bool) {
        active = enabled
        if enabled { resumeSequence += 1 }
        defaults.set(enabled, forKey: Self.key)
    }
}

struct AutoChip: View {
    @Environment(\.theme) private var t
    @ObservedObject var auto: AutoSwitch
    var compact = false

    var body: some View {
        // As Android AutoChip: rounded 6, accent tint 18 % + accent border when on, panel + line when off.
        let shape = RoundedRectangle(cornerRadius: 6)
        Text(auto.active ? L("AUTO ON") : L("AUTO OFF"))
            .font(t.font(compact ? 10 : 12, .bold)).lineLimit(1)
            .padding(.horizontal, compact ? 5 : 10).padding(.vertical, 7).frame(minHeight: 44)
            .foregroundStyle(auto.active ? t.accent : t.dim)
            .background(shape.fill(auto.active ? t.accent.opacity(0.18) : t.panel))
            .overlay(shape.stroke(auto.active ? t.accent : t.line, lineWidth: 1))
            .contentShape(shape)
            .gesture(LongPressGesture(minimumDuration: 0.5).exclusively(before: TapGesture()).onEnded { value in
                switch value {
                case .first: auto.setEnabled(false)
                case .second: auto.setEnabled(true)
                }
            })
            .accessibilityAddTraits(.isButton)
            .accessibilityIdentifier("auto.route")
            .accessibilityHint(auto.active ? L("Hold to turn automatic navigation off") : L("Tap to turn automatic navigation on"))
            .accessibilityAction { auto.setEnabled(!auto.active) }
    }
}

private struct GameStrip: View {
    @State private var showPerformance = UserDefaults.standard.string(forKey: "liveShot") == "performance"

    private var performance: [(String, String)] {
        guard link.supportsV4, let d = link.telemetry?.frames?.game?.debug else { return [] }
        var rows: [(String, String)] = []
        func add(_ label: String, _ value: Double?, _ unit: String = "") {
            if let value { rows.append((label, Fmt.num(value, 2) + " " + unit)) }
        }
        func count(_ label: String, _ value: Int64?, _ unit: String = "") {
            if let value { rows.append((label, String(value) + " " + unit)) }
        }
        add("FPS", d.fps)
        add(L("Frame"), d.frameTimeMs, L("ms"))
        add(L("Main thread"), d.mainThreadMs, L("ms"))
        add(L("Render thread"), d.renderThreadMs, L("ms"))
        add("GPU", d.gpuMs, L("ms"))
        count(L("VRAM used"), d.vram?.usedMb, L("MB"))
        count(L("VRAM budget"), d.vram?.budgetMb, L("MB"))
        count(L("Incoming"), d.network?.bitsPerSecondIn, L("bit/s"))
        count(L("Outgoing"), d.network?.bitsPerSecondOut, L("bit/s"))
        add(L("Server FPS"), d.server?.fps)
        add(L("Server min"), d.server?.minFrameTimeMs, L("ms"))
        add(L("Server max"), d.server?.maxFrameTimeMs, L("ms"))
        count(L("Hitches"), d.server?.hitchCount)
        if let ms = d.universeTimeUnixMs {
            rows.append((L("Universe time"), Date(timeIntervalSince1970: Double(ms) / 1000).ISO8601Format()))
        }
        return rows
    }
    @Environment(\.theme) private var t
    let link: Link

    private var error: String? {
        let reason = link.lastResult?.reason
        if link.telemetry?.status == "unauthenticated" || reason == "UNAUTHENTICATED" {
            return L("The game wants its telemetry passphrase — on the PC: Settings → Game folder → Find or choose…")
        }
        switch reason {
        case "RATE_LIMITED": return L("Wait before tapping again")
        case "FILTERED": return L("The game blocked this action")
        case "MAP_INACTIVE": return L("Switch to the matching game mode")
        case "HOLD_NOT_ALLOWED": return L("Tap without holding")
        case "UNKNOWN_ACTION": return L("Action unavailable in this build")
        case "FAILED": return L("Check the game connection")
        case "TRIGGER_ACTIONS_OFF": return L("Turn on Trigger Actions in the game's telemetry settings")
        default:
            if reason?.hasPrefix("control from") == true { return L("Control is off on the PC (tray → Allow control from iPad)") }
            if reason?.hasPrefix("no key bound") == true { return L("no key bound") }
            if reason?.hasPrefix("Star Citizen is not") == true { return L("Bring Star Citizen to the front") }
            return nil
        }
    }

    private var parts: [String] {
        guard link.phase == .demo || link.isConnected,
              let tel = link.telemetry, (tel.age?["game"] ?? 0) <= 5,
              !["off", "ended", "unavailable", "error"].contains(tel.status ?? ""),
              let game = tel.frames?.game else { return [] }
        var words: [String] = []
        switch game.phase {
        case "MENU": words.append(L("MENU"))
        case "LOADING": words.append(L("LOADING"))
        case "IN_GAME": words.append(L("IN GAME"))
        default: break
        }
        let debug = game.debug
        if let fps = debug?.fps, fps > 0 { words.append(Fmt.num(fps) + " FPS") }
        if let ping = debug?.network?.pingMs, ping > 0 { words.append(L("Ping") + " " + Fmt.num(ping) + " " + L("ms")) }
        if let loss = debug?.network?.packetLossPercent, loss > 0 { words.append(L("Loss") + " " + Fmt.num(loss, 2) + "%") }
        if let name = debug?.shardName ?? game.logShard, !name.isEmpty { words.append(name) }
        return words
    }

    var body: some View {
        let rows = performance
        if error != nil || !parts.isEmpty || !rows.isEmpty {
            let enabled = error == nil && !rows.isEmpty
            Button { showPerformance = true } label: {
            HStack(spacing: 7) {
                if error != nil { Image(systemName: "exclamationmark.triangle") }
                Text(error ?? (parts.isEmpty ? L("Performance") : parts.joined(separator: "  ·  "))).lineLimit(3)
                if enabled { Image(systemName: "chevron.up") }
                Spacer(minLength: 0)
            }
            .font(t.font(12, .semibold)).monospacedDigit()
            .foregroundStyle(error != nil ? t.caution : t.text)
            .padding(.horizontal, 14).padding(.vertical, 4).background(t.panel)
            }.buttonStyle(.plain).disabled(!enabled)
            .sheet(isPresented: $showPerformance) {
                ScrollView {
                    Panel(title: L("Performance")) {
                        Button(L("Close")) { showPerformance = false }
                        ForEach(rows, id: \.0) { row in
                            HStack { Text(row.0); Spacer(); Text(row.1).monospacedDigit() }
                                .font(t.font(14)).foregroundStyle(t.text)
                        }
                    }.padding()
                }.background(t.bg).environment(\.theme, t)
            }
        }
    }
}
