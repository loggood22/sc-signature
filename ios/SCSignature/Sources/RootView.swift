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
        case "ship", "scanner", "body": return true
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
    @AppStorage("themeOverride") private var themeOverride = "auto"
    @AppStorage("masterCautionEnabled") private var masterCautionEnabled = true
    @AppStorage("masterCautionBlinking") private var masterCautionBlinking = true
    @AppStorage("masterCautionColor") private var masterCautionColor = "red"
    /// English is the default on every device.
    @AppStorage(Lang.storageKey) private var language = "en"
    /// Screenshot/test aids: `-oneTapCode 123456`; add `-openSettings -openConnectionFallback` for fallback.
    @State private var showSettings = ProcessInfo.processInfo.arguments.contains("-openSettings")
    @State private var showAbout = false
    @StateObject private var auto = AutoSwitch()
    @Environment(\.scenePhase) private var scenePhase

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
        if themeOverride != "auto", let t = Theme.byID(themeOverride) { return t }
        if onFoot { return Theme.forVehicle(manufacturer: nil, className: nil) }
        let v = link.telemetry?.vehicle
        if let id = v?.theme, let t = Theme.byID(id) { return t }
        return Theme.forVehicle(manufacturer: v?.manufacturerName ?? v?.manufacturer, className: v?.className)
    }

    var body: some View {
        let t = theme
        GeometryReader { geo in
        VStack(spacing: 0) {
            if link.oneTap.stage != .connected && link.phase != .demo {
                OneTapLanding(link: link) { showSettings = true }
            } else {
                header(t)
                LinkBanner(link: link)
                TabView(selection: pageSelection) {
                // V3 pages fill the visible page: tapes and columns stretch, the pilot strip sits at the bottom
                FillPage(pad: Q.dense(geo.size.height) ? 6 : 14) { h in shipPage(fill: h) }
                    .tag("ship")
                Group {
                    ScrollView {
                        ScannerView(scan: link.scan, history: link.history, telemetry: link.telemetry)
                            .padding(.horizontal, 28).padding(.vertical, 18)
                    }
                }
                .tag("scanner")
                FillPage(pad: Q.dense(geo.size.height) ? 6 : 14) { h in
                    BodyV3View(telemetry: link.telemetry, link: link, fillHeight: h)
                }
                .tag("body")
                }
                .tabViewStyle(.page(indexDisplayMode: .never))
            }
            footer(t)
        }
        .environment(\.horizontalSizeClass, geo.size.width < 950 ? .compact : .regular)
        .environment(\.pageWidth, geo.size.width)
        .environment(\.pageHeight, geo.size.height)
        }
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
        .sheet(isPresented: $showAbout) {
            AboutView().environment(\.theme, t).overlay { cautionOverlay }
        }
        .overlay {
            cautionOverlay
        }
        .onChange(of: demoEnabled) { _, _ in link.restart() }
        .onAppear {
            UIApplication.shared.isIdleTimerDisabled = true  // the screen stays on while the app is open
            #if DEBUG
            let args = ProcessInfo.processInfo.arguments
            if let at = args.firstIndex(of: "-oneTapCode"), args.indices.contains(at + 1) {
                link.injectOneTapForPreview(code: args[at + 1]); return
            }
            #endif
            let defaults = UserDefaults.standard
            if defaults.bool(forKey: "demoTour") { tab = "ship" }
            else if defaults.bool(forKey: "demoShot") {
                let requested = defaults.string(forKey: "tab") ?? "scanner"
                tab = ["ship", "scanner", "body"].contains(requested) ? requested : "scanner"
            }
            link.start()
            if ProcessInfo.processInfo.arguments.contains("-reversePairing") { link.connectPC() }
        }
        // the PC decides the screen (one source for iPad, iPhone and Android); the app only follows it
        .onChange(of: link.modeSeq) { _, _ in
            guard auto.active, let target = link.modeTab else { return }
            let next = currentRoute(target)
            if next != tab {
                withAnimation(.easeOut(duration: 0.12)) { tab = next }
            }
        }
        .onChange(of: availability, initial: true) { _, current in
            guard link.navigation.receivedTelemetry && link.navigation.receivedMode else { return }
            let next = current.selection(tab)
            if next != tab { tab = next }
        }
        .onChange(of: scenePhase) { _, phase in
            UIApplication.shared.isIdleTimerDisabled = phase == .active
            #if DEBUG
            if ProcessInfo.processInfo.arguments.contains("-oneTapCode") || UserDefaults.standard.string(forKey: "snapshotDir") != nil { return }
            #endif
            link.appActive(phase == .active)
        }
    }

    private func currentRoute(_ target: String) -> String {
        if availability.onFoot { return "body" }
        if target == "scanner", link.navigation.context == "turret" { return "ship" }
        return availability.selection(target)
    }

    private var cautionOverlay: some View {
        TimelineView(.periodic(from: .now, by: 1)) { timeline in
            let fresh = link.phase == .demo || (link.oneTap.stage == .connected
                && link.lastTelemetry.map { timeline.date.timeIntervalSince($0) <= 6 } == true
                && link.telemetry?.isStale("vehicle") == false)
            MasterCautionOverlay(annunciators: fresh ? link.telemetry?.vehicle?.annunciators : nil,
                             enabled: masterCautionEnabled, blinkingEnabled: masterCautionBlinking,
                             colorStyle: masterCautionColor, shipAccent: theme.accent)
        }
    }

    /// SHIP: the V3 dashboard while there is telemetry; vehicles and turrets keep the older full view.
    @ViewBuilder private func shipPage(fill: CGFloat) -> some View {
        let tel = link.telemetry
        if tel?.frames?.vehicle != nil, tel?.context != "turret", tel?.context != "vehicle" {
            ShipV3View(telemetry: tel, history: link.history, link: link, demoScans: link.phase == .demo,
                       frozenDemo: link.frozenDemo, fillHeight: fill)
        } else {
            ShipView(telemetry: tel)
        }
    }

    private func header(_ t: Theme) -> some View {
        let v = link.telemetry?.vehicle
        return HeaderBar(tab: $tab, status: link.phase.text, telemetryStatus: link.telemetry?.status,
                         onSettings: { showSettings = true }, onAbout: { showAbout = true },
                         auto: auto,
                         ship: onFoot ? actorStatus : (v?.displayName ?? v?.name),
                         maker: onFoot ? nil : v?.manufacturerName, modeText: nil,
                         lastMessage: link.lastMessage, availability: availability, onFoot: onFoot)
    }

    private func footer(_ t: Theme) -> some View {
        FooterBar(last: link.lastMessage, demo: link.phase == .demo)
    }
}

struct OneTapLanding: View {
    @Environment(\.theme) private var t
    let link: Link
    let help: () -> Void

    var body: some View {
        GeometryReader { geo in
            ScrollView {
                VStack(spacing: geo.size.height < 440 ? 12 : 22) {
                    Image(systemName: "antenna.radiowaves.left.and.right").font(.system(size: 38)).foregroundStyle(t.accent)
                    Text(link.oneTap.stage == .comparing ? L("Pair with PC") : L("Looking for the PC…"))
                        .font(t.font(30, .bold, heading: true)).multilineTextAlignment(.center)
                    Text(displayComparisonCode(link.oneTap.comparisonCode))
                        .font(.system(size: 56, weight: .bold, design: .monospaced)).monospacedDigit().minimumScaleFactor(0.65).lineLimit(1)
                        .padding(12).background(ThemedFrame(corner: t.corner).fill(t.panel))
                    Text(link.oneTap.stage == .comparing
                         ? L("Choose “Yes” on the PC only if it shows these same six digits.")
                         : L("Keep this app open. The six digits will appear when the PC finds this device."))
                        .font(t.font(20)).foregroundStyle(t.dim).multilineTextAlignment(.center)
                    Button(L("If it doesn’t connect"), action: help).buttonStyle(.bordered)
                }
                .padding(.horizontal, 20).padding(.vertical, 12)
                .frame(maxWidth: 760).frame(maxWidth: .infinity, minHeight: geo.size.height)
            }
        }.background(t.bg)
    }
}

/// Always-visible connection line: words plus a distinct icon shape per state (never colour alone).
struct LinkBanner: View {
    @Environment(\.theme) private var t
    let link: Link
    /// V3: the header shows "LINK OK · n s"; the big line appears only when something is wrong.
    var onlyProblems = false

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { ctx in
            let (icon, text, warn) = state(now: ctx.date)
            if !onlyProblems || warn {
            HStack(spacing: 12) {
                Image(systemName: icon).font(.system(size: 15, weight: .semibold))
                Text(text).font(t.font(15, .semibold)).lineLimit(2).minimumScaleFactor(0.7)
                Spacer(minLength: 0)
            }
            .foregroundStyle(warn ? t.caution : t.text)
            .padding(.horizontal, 18).padding(.vertical, 5)
            .background(warn ? t.caution.opacity(0.12) : t.panel)
            .overlay(alignment: .bottom) { Rectangle().fill(t.line).frame(height: t.lineWidth) }
            }
        }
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
            return ("lock.fill", why + " " + L("(gear button)"), true)
        case .demo:
            return ("play.rectangle", L("Demo data — not connected to a PC"), false)
        case .connecting(let name):
            return ("arrow.triangle.2.circlepath", L("Connecting to %@…", name), false)
        case .idle, .searching, .failed:
            let pinHint = link.hasPairing ? "" : L(" · pair with the PC (gear button)")
            return ("magnifyingglass",
                    L("Searching for PC… (check: same Wi-Fi, “Tablet” button on the PC, firewall)") + pinHint, true)
        }
    }
}

struct HeaderBar: View {
    @Environment(\.theme) private var t
    @Binding var tab: String
    let status: String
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
    @State private var notHere: String?

    private func unavailable(_ id: String) -> Bool {
        onFoot && id == "ship"
    }

    /// (title in the interface language, tab id)
    static var tabs: [(String, String)] { [(L("Ship"), "ship"), (L("Scanner"), "scanner"), (L("On foot"), "body")] }

    var body: some View {
        let visible = Self.tabs.filter { availability.includes($0.1) }
        VStack(spacing: 4) {
            HStack(spacing: 12) {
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
                Spacer(minLength: 0)
                if let auto { AutoChip(auto: auto) }
                Button(action: onSettings) { Image(systemName: "gearshape") }.accessibilityLabel(L("Settings")).accessibilityIdentifier("open.settings")
                Button(action: onAbout) { Image(systemName: "info.circle") }.accessibilityLabel(L("About"))
            }
            ScrollViewReader { reader in
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: sizeClass == .compact ? 14 : 24) {
                        ForEach(visible, id: \.1) { item in tabButton(item.0, item.1).id(item.1) }
                    }
                }
                .onChange(of: tab, initial: true) { _, next in reader.scrollTo(next, anchor: .center) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .font(.system(size: 19)).tint(t.accent).foregroundStyle(t.text)
        .padding(.horizontal, sizeClass == .compact ? 14 : 22).padding(.bottom, 3)
        .background(t.panel)
        .overlay(alignment: .bottom) { Rectangle().fill(t.line).frame(height: t.lineWidth) }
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
                Text(title.uppercased())
                    .font(t.font(sizeClass == .compact ? 14 : 16, tab == id ? .bold : .regular, heading: true)).tracking(2.2)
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

struct SettingsView: View {
    @Environment(\.theme) private var t
    @Environment(\.dismiss) private var dismiss
    let link: Link
    @AppStorage("instrumentLayout") private var instrumentLayout = InstrumentLayout.ribbons.rawValue
    @State private var code = ""
    @AppStorage("demo") private var demo = false
    @AppStorage("themeOverride") private var themeOverride = "auto"
    @AppStorage("scannerLayout") private var scannerLayout = "a"
    @AppStorage(Lang.storageKey) private var language = "en"
    @AppStorage("masterCautionEnabled") private var masterCautionEnabled = true
    @AppStorage("masterCautionBlinking") private var masterCautionBlinking = true
    @State private var fallbackOpen = ProcessInfo.processInfo.arguments.contains("-openConnectionFallback")
    @AppStorage("masterCautionColor") private var masterCautionColor = "red"

    var body: some View {
        NavigationStack {
            Form {
                Section(L("Pair with PC")) {
                    if link.reverseAddress != nil || link.reverseCode != nil {
                        Text(displayComparisonCode(link.reverseCode)).font(.system(size: 34, weight: .bold, design: .monospaced))
                        Text(link.reverseCode == nil
                             ? L("Keep this screen open. The PC is finding this device; the six digits appear when it connects.")
                             : L("The PC must show the same six digits. Choose Yes on the PC only when they match."))
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                    DisclosureGroup(L("If it doesn’t connect"), isExpanded: $fallbackOpen) {
                        if let qr = link.reverseQR, let image = pairingQR(qr) {
                            Image(uiImage: image).interpolation(.none).resizable().frame(width: 160, height: 160)
                                .accessibilityLabel(L("QR code with this device address"))
                        }
                        if let address = link.reverseAddress { Text(L("Device address / QR text: %@", address)).font(.footnote) }
                        Text(L("On the PC: tray icon → Pair a new device… It shows a code for 2 minutes; type it here."))
                            .font(.footnote).foregroundStyle(.secondary)
                        TextField(L("Code from the PC (XXXX-XXXX)"), text: $code)
                            .textInputAutocapitalization(.characters).autocorrectionDisabled()
                        if link.found.count > 1 {
                            ForEach(link.found) { f in
                                Button(L("Pair with %@", f.name)) { link.pair(code: code, with: f); code = ""; dismiss() }
                                    .disabled(Pairing.normalize(code) == nil)
                            }
                        } else {
                            Button(L("Pair")) { link.pair(code: code); code = ""; dismiss() }
                                .disabled(link.found.isEmpty || Pairing.normalize(code) == nil)
                        }
                    }
                    ForEach(link.paired) { p in
                        HStack {
                            VStack(alignment: .leading) {
                                Text(p.name)
                                Text(L("PC id %@", Pairing.shortID(p.fp)))
                                    .font(.system(.footnote, design: .monospaced))
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            Button(L("Forget"), role: .destructive) { link.forget(p) }
                        }
                    }
                }
                .listRowBackground(t.panel)
                Section(L("Language")) {
                    HStack(spacing: 5) {
                        ForEach(Lang.supported, id: \.self) { code in
                            languageChoice(code, Lang.displayName(code))
                        }
                    }
                }
                .listRowBackground(t.panel)
                Section(L("PC")) {
                    ForEach(link.found) { f in
                        Button(L("Connect to %@", f.name)) { link.connect(name: f.name, endpoint: f.endpoint); dismiss() }
                    }
                    if link.found.isEmpty { Text(L("No PC found on this network yet")).foregroundStyle(.secondary) }
                    Toggle(L("Demo data (no PC)"), isOn: $demo)
                    Button(L("Reconnect")) { link.restart(); dismiss() }
                }
                .listRowBackground(t.panel)
                Section(L("Diagnostics")) {
                    LabeledContent(L("Local connection"), value: link.phase.text)
                    LabeledContent(L("Nearby PCs"), value: String(link.found.count))
                    LabeledContent(L("Known PCs"), value: String(link.paired.count))
                    if let server = link.serverName { LabeledContent(L("PC"), value: server) }
                }
                .listRowBackground(t.panel)
                Section(L("Warning frame")) {
                    Toggle(L("Warning frame"), isOn: $masterCautionEnabled)
                    Toggle(L("Blinking"), isOn: $masterCautionBlinking)
                        .disabled(!masterCautionEnabled)
                    Picker(L("Frame colour"), selection: $masterCautionColor) {
                        Text(L("Red (default)")).tag("red")
                        Text(L("Yellow and black")).tag("yellow_black")
                        Text(L("White")).tag("white")
                        Text(L("Turquoise")).tag("turquoise")
                        Text(L("Ship colour")).tag("ship")
                    }
                }
                .listRowBackground(t.panel)
                Section(L("Ship instruments")) {
                    Picker(L("Ship instruments"), selection: $instrumentLayout) {
                        ForEach(InstrumentLayout.allCases, id: \.self) { layout in
                            Text(L(layout.rawValue)).tag(layout.rawValue)
                        }
                    }.pickerStyle(.inline)
                }
                .listRowBackground(t.panel)
                Section(L("Scanner layout")) {
                    Picker(L("Scanner layout"), selection: $scannerLayout) {
                        Text(L("Classic")).tag("classic")
                        Text(L("A — one centred card")).tag("a")
                        Text(L("B — number and answer side by side")).tag("b")
                    }
                    .pickerStyle(.segmented)
                }
                .listRowBackground(t.panel)
                Section(L("Theme")) {
                    Picker(L("Theme"), selection: $themeOverride) {
                        Text(L("Automatic — by the ship's manufacturer")).tag("auto")
                        ForEach(Theme.all) { th in
                            VStack(alignment: .leading) {
                                Text(th.name)
                                Text(L(th.mood)).font(.footnote).foregroundStyle(.secondary)
                            }.tag(th.id)
                        }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                }
            }
            .safeAreaInset(edge: .bottom, spacing: 0) { FooterBar(last: nil).background(t.bg) }
            .toolbarBackground(t.bg, for: .navigationBar)
            .scrollContentBackground(.hidden).background(t.bg).tint(t.accent)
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

private func pairingQR(_ text: String) -> UIImage? {
    guard let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
    filter.setValue(Data(text.utf8), forKey: "inputMessage")
    filter.setValue("M", forKey: "inputCorrectionLevel")
    guard let output = filter.outputImage?.transformed(by: CGAffineTransform(scaleX: 8, y: 8)) else { return nil }
    return UIImage(ciImage: output)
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
                    Text(L("Shows what a scanner signature means, live ship and on-foot telemetry, and your one-tap controls. Every tap sends exactly one key press, only when you allow control on the PC."))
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
    private let defaults: UserDefaults
    private static let key = "autoRouteEnabled"

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        active = defaults.object(forKey: Self.key) as? Bool ?? true
    }

    func setEnabled(_ enabled: Bool) {
        active = enabled
        defaults.set(enabled, forKey: Self.key)
    }
}

struct AutoChip: View {
    @Environment(\.theme) private var t
    @ObservedObject var auto: AutoSwitch

    var body: some View {
        Text(auto.active ? L("AUTO ON") : L("AUTO OFF"))
            .font(t.font(13, .bold)).tracking(1)
            .padding(.horizontal, 10).frame(minHeight: 44)
            .foregroundStyle(auto.active ? t.bg : t.text)
            .background(Capsule().fill(auto.active ? t.accent : Color.clear))
            .overlay(Capsule().stroke(auto.active ? t.accent : t.dim, lineWidth: 1.5))
            .contentShape(Capsule())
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

/// A scrolling page whose content is told the visible height (it may still scroll on small screens).
struct FillPage<Content: View>: View {
    let pad: CGFloat
    @ViewBuilder var content: (CGFloat) -> Content

    var body: some View {
        GeometryReader { g in
            ScrollView {
                let margin: CGFloat = g.size.width < 600 ? 14 : 22
                content(max(0, g.size.height - 2 * pad))
                    .frame(width: max(0, g.size.width - 2 * margin))
                    .padding(.horizontal, margin).padding(.vertical, pad)
            }
        }
    }
}
