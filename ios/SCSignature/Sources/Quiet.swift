import SwiftUI

/// V3 "quiet and simple" kit (concept 22.11, Fable): no boxes, a group is a title, one thin line and air;
/// state is a word (ACT / ARM / OFF / ON, "—" when the game did not send it); one accent for alarms
/// (caution / alert colours), everything else three tones of the theme; four font sizes; tabular digits.
/// The Gatac slant only on annunciator lamps and gauge segments, and only for verified cockpit themes.
/// Width of the page, set at the top (RootView / snapshots): side columns and lamps shrink on 11" iPads.
private struct PageWidthKey: EnvironmentKey { static let defaultValue: CGFloat = 1376 }
private struct PageHeightKey: EnvironmentKey { static let defaultValue: CGFloat = 1032 }
extension EnvironmentValues {
    var pageWidth: CGFloat {
        get { self[PageWidthKey.self] }
        set { self[PageWidthKey.self] = newValue }
    }
    /// Height of the whole screen: below 900 pt (11" iPads, 820 pt) the V3 pages go dense to fit without scrolling.
    var pageHeight: CGFloat {
        get { self[PageHeightKey.self] }
        set { self[PageHeightKey.self] = newValue }
    }
}

enum Q {
    static func dense(_ h: CGFloat) -> Bool { h < 900 }
    static func side(_ w: CGFloat) -> CGFloat { w < 1300 ? 272 : 340 }
    static func lamp(_ w: CGFloat) -> CGFloat { w < 650 ? min(124, max(88, (w - 90) / 2)) : (w < 1300 ? 136 : 160) }
    static func step(_ w: CGFloat) -> CGFloat { w < 1300 ? 8 : 16 }
    static let s: CGFloat = 13      // labels, small values
    static let m: CGFloat = 17      // rows
    static let l: CGFloat = 30      // numbers
    static let xl: CGFloat = 52     // the main numbers
}

/// Group title + one thin line.
struct QSection<Content: View>: View {
    @Environment(\.theme) private var t
    let title: String
    var trailing: String? = nil
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            VStack(spacing: 6) {
                HStack(alignment: .firstTextBaseline) {
                    Text(title.uppercased()).font(t.font(Q.s, .semibold)).tracking(2.2).foregroundStyle(t.dim).lineLimit(1)
                    Spacer(minLength: 8)
                    if let trailing {
                        Text(trailing.uppercased()).font(t.font(Q.s, .medium)).tracking(1.6).foregroundStyle(t.dim.opacity(0.8))
                            .lineLimit(1)
                    }
                }
                HStack(spacing: 3) {
                    ThemedFrame(corner: t.corner).fill(t.accent).frame(width: t.chevrons ? 34 : 24, height: max(2, t.lineWidth))
                    Rectangle().fill(t.line).frame(height: t.lineWidth)
                }
            }
            content
        }
        .frame(maxWidth: .infinity, alignment: .topLeading)
    }
}

/// Label left, value right in one column; `off` = muted together with its label.
struct QRow: View {
    @Environment(\.theme) private var t
    let label: String
    let value: String
    var extra: String? = nil
    var off = false
    var size: CGFloat = Q.m

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 4) {
            // V3: four sizes, nothing below 13 pt; a long label is cut, never shrunk
            Text(label.uppercased()).font(t.font(Q.s, .medium)).tracking(0.4)
                .foregroundStyle(off ? t.dim.opacity(0.6) : t.dim).lineLimit(1).truncationMode(.tail)
            Spacer(minLength: 6)
            Text(value).font(t.font(max(Q.s, size), .semibold)).monospacedDigit()
                .foregroundStyle(off ? t.dim.opacity(0.6) : t.text).lineLimit(1)
            if let extra {
                Text(extra).font(t.font(Q.s)).monospacedDigit().foregroundStyle(t.dim).frame(minWidth: 52, alignment: .trailing)
            }
        }
    }
}

/// A labelled big number (MASS 48 626).
struct QBig: View {
    @Environment(\.theme) private var t
    let label: String
    let value: String
    var unit: String = ""
    var size: CGFloat = Q.xl

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label.uppercased()).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text(value).font(t.font(size, .bold, heading: true)).monospacedDigit().foregroundStyle(t.text)
                    .lineLimit(1).minimumScaleFactor(0.5)
                if !unit.isEmpty { Text(unit).font(t.font(Q.m)).foregroundStyle(t.dim) }
            }
        }
    }
}

enum QFmt {
    static func thousands(_ v: Double?, _ digits: Int = 0) -> String {
        guard let v, v.isFinite else { return "—" }
        let f = NumberFormatter()
        f.numberStyle = .decimal
        f.locale = Fmt.posix
        f.decimalSeparator = "."
        f.usesGroupingSeparator = true
        f.groupingSeparator = "\u{2009}"
        f.minimumFractionDigits = digits
        f.maximumFractionDigits = digits
        return f.string(from: NSNumber(value: v)) ?? "—"
    }

    static func word(_ s: SettingValue?) -> (String, Bool) {
        guard let s else { return ("—", true) }
        switch s {
        case .flag(let b): return (b ? L("ON") : L("OFF"), !b)
        case .availability(let a):
            if a.enabled == true && a.active == true { return (L("ACT"), false) }
            if a.enabled == true { return (L("ARM"), false) }
            return (L("OFF"), true)
        }
    }
}

/// Segment bar; slanted segments only for verified cockpit themes (Gatac).
struct QSegBar: View {
    @Environment(\.theme) private var t
    let fraction: Double?
    var segments = 14
    var height: CGFloat = 10

    var body: some View {
        GeometryReader { geo in
            let gap: CGFloat = 3
            let w = max(1, (geo.size.width - gap * CGFloat(segments - 1)) / CGFloat(segments))
            let on = fraction.map { Int(($0 * Double(segments)).rounded()) } ?? 0
            HStack(spacing: gap) {
                ForEach(0 ..< segments, id: \.self) { i in
                    let shape = t.verified ? AnyShape(Slanted(skew: height * 0.45)) : AnyShape(Rectangle())
                    if fraction == nil {
                        shape.stroke(t.line, style: StrokeStyle(lineWidth: 1, dash: [2, 2])).frame(width: w)
                    } else {
                        shape.fill(i < on ? t.accent : t.line.opacity(0.7)).frame(width: w)
                    }
                }
            }
        }
        .frame(height: height)
    }
}

// MARK: - annunciators (V3: normal = dim outline without word; OFF = dashed + word; MINOR = double frame
// + triangle; MAJOR = filled + octagon; unknown = dotted). QDRV is printed "QTM", as in the game.

struct QLamp: View {
    @Environment(\.theme) private var t
    @Environment(\.pageWidth) private var pageWidth
    @Environment(\.pageHeight) private var pageHeight
    let key: String
    let state: String?
    var mirrored = false

    static func title(_ key: String) -> String { key == "qdrv" ? "QTM" : key.uppercased() }

    var body: some View {
        let s = state ?? ""
        let skew: CGFloat = t.verified ? 11 : 0
        let shape = t.verified ? AnyShape(Slanted(skew: mirrored ? -skew : skew)) : AnyShape(Rectangle())
        let minor = s.hasPrefix("MINOR"), major = s.hasPrefix("MAJOR")
        let flash = s.hasSuffix("FLASHING")
        // the slanted sides eat width: inner margin = slant + 6 pt (+ the inner frame of MINOR)
        let inset = skew + 6 + (minor ? 4 : 0)
        // full and short state word (the lamp title itself is the cockpit's and stays as printed there)
        let word: (String, String)? = s == "OFF" ? (L("OFF"), L("OFF·short")) : minor ? (L("MINOR"), L("MINOR·short"))
            : major ? (L("MAJOR"), L("MAJOR·short")) : nil
        func row(_ full: Bool, icon: Bool) -> some View {
            HStack(spacing: full ? 6 : 3) {
                if icon && major { Image(systemName: "exclamationmark.octagon.fill").font(.system(size: 13, weight: .bold)) }
                if icon && minor { Image(systemName: "exclamationmark.triangle").font(.system(size: 12, weight: .semibold)) }
                Text(Self.title(key)).font(t.font(Q.m, major || minor ? .bold : .semibold)).tracking(full ? 2 : 1)
                if let word { Text(full ? word.0 : word.1).font(t.font(Q.s, .bold)).tracking(full ? 1 : 0) }
                if flash && full { Text(L("FLASH")).font(t.font(Q.s, .bold)) }
            }
            .fixedSize()
        }
        // longest first; the state word always stays (shortened before anything else goes)
        return TimelineView(.periodic(from: .now, by: 0.5)) { ctx in
        // flashing: fades to 60 % and back, stays readable (FLASH word when it fits)
        let dim = flash && Int(ctx.date.timeIntervalSince1970 * 2) % 2 == 0
        ViewThatFits(in: .horizontal) {
            row(true, icon: true)
            row(false, icon: true)
            row(false, icon: false)
        }
        .padding(.horizontal, inset)
        .foregroundStyle(major ? t.bg : minor ? t.caution : s == "NOMINAL" ? t.dim : t.text.opacity(0.85))
        .frame(width: Q.lamp(pageWidth), height: Q.dense(pageHeight) ? 28 : 36)
        .background(shape.fill(major ? t.alert : .clear))
        .overlay {
            switch true {
            case s.isEmpty: shape.stroke(t.line, style: StrokeStyle(lineWidth: 1, dash: [1, 3]))
            case s == "OFF": shape.stroke(t.dim.opacity(0.7), style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
            case minor: ZStack { shape.stroke(t.caution, lineWidth: 2); shape.inset(by: 4).stroke(t.caution, lineWidth: 1) }
            case major: shape.stroke(t.text, lineWidth: 2.5)
            default: shape.stroke(t.line, lineWidth: 1)
            }
        }
        .opacity(dim ? 0.6 : 1)
        }
    }
}

private extension AnyShape {
    func inset(by d: CGFloat) -> some Shape { InsetWrap(base: self, d: d) }
}

private struct InsetWrap: Shape {
    let base: AnyShape
    let d: CGFloat
    func path(in rect: CGRect) -> Path { base.path(in: rect.insetBy(dx: d, dy: d)) }
}

/// Two staircase stacks in the Hyun cockpit style: left PWR…COOL steps right going
/// down, tags lean "\"; right QTM…MISL steps left going down, tags lean "/" (mirror image).
struct LampStairs<Middle: View>: View {
    @Environment(\.theme) private var t
    @Environment(\.pageWidth) private var pageWidth
    @Environment(\.pageHeight) private var pageHeight
    let annunciators: [String: String]?
    var step: CGFloat? = nil
    @ViewBuilder var middle: Middle

    var body: some View {
        let st = step ?? Q.step(pageWidth)
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: Q.dense(pageHeight) ? 5 : 8) {
                ForEach(Array(LampNames.left.enumerated()), id: \.offset) { i, k in
                    QLamp(key: k, state: annunciators?[k], mirrored: true).padding(.leading, CGFloat(i) * st)
                }
            }
            Spacer(minLength: 0)
            middle
            Spacer(minLength: 0)
            VStack(alignment: .trailing, spacing: Q.dense(pageHeight) ? 5 : 8) {
                ForEach(Array(LampNames.right.enumerated()), id: \.offset) { i, k in
                    QLamp(key: k, state: annunciators?[k]).padding(.trailing, CGFloat(i) * st)
                }
            }
        }
    }
}

enum LampNames {
    static let left = ["pwr", "wpn", "thr", "shld", "cool"]
    static let right = ["qdrv", "radr", "prox", "hit", "misl"]
}

extension LampStairs where Middle == EmptyView {
    init(annunciators: [String: String]?, step: CGFloat? = nil) {
        self.init(annunciators: annunciators, step: step) { EmptyView() }
    }
}

/// Compact replica of one lamp above the in-game MFD. It intentionally omits explanatory prose:
/// fill, double outline and blinking carry the state, while the permanent abbreviation remains
/// readable for colour-blind pilots.
private struct CockpitLamp: View {
    @Environment(\.theme) private var t
    let key: String
    let state: String?
    let mirrored: Bool

    var body: some View {
        let s = state ?? ""
        let minor = s.hasPrefix("MINOR"), major = s.hasPrefix("MAJOR")
        let active = minor || major
        let signal = major ? t.alert : t.caution
        let available = !s.isEmpty && s != "OFF"
        let shape = AnyShape(ThemedFrame(corner: t.corner))
        TimelineView(.periodic(from: .now, by: 0.32)) { ctx in
            let dim = s.hasSuffix("FLASHING") && Int(ctx.date.timeIntervalSince1970 / 0.32) % 2 == 0
            HStack(spacing: 3) {
                if active { Image(systemName: major ? "exclamationmark.octagon.fill" : "exclamationmark.triangle.fill").font(.system(size: 10)) }
                if s.isEmpty { Text("?").font(t.font(10, .bold)) }
                Text(QLamp.title(key)).font(t.font(12, active ? .bold : .semibold)).tracking(1)
            }
                .foregroundStyle(active ? t.bg : available ? t.lamp : t.dim)
                .lineLimit(1)
                .frame(minWidth: 54, maxWidth: .infinity, minHeight: 34, maxHeight: 34)
                .background(shape.fill(active ? signal.opacity(major ? 0.86 : 0.78) : .clear))
                .overlay {
                    ZStack {
                        shape.stroke(t.lamp.opacity(available ? 0.94 : 0.5), style: StrokeStyle(lineWidth: major ? 2.5 : 1.3, dash: available ? [] : [3, 2]))
                        if active { shape.inset(by: 3.5).stroke(t.bg.opacity(0.46), lineWidth: 0.8) }
                    }
                }
                .opacity(dim ? 0.48 : 1)
                .accessibilityLabel(Text("\(QLamp.title(key)) \(s)"))
        }
    }
}

private struct CockpitLampBank: View {
    let keys: [String]
    let annunciators: [String: String]?
    let mirrored: Bool

    var body: some View {
        HStack(spacing: 5) {
            ForEach(keys, id: \.self) { key in
                CockpitLamp(key: key, state: annunciators?[key], mirrored: mirrored)
            }
        }
        .frame(maxWidth: .infinity)
    }
}

/// The two five-lamp banks from the current Star Citizen cockpit, visible on every telemetry page.
struct AlertLine: View {
    let annunciators: [String: String]?

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 22) {
                CockpitLampBank(keys: LampNames.left, annunciators: annunciators, mirrored: true)
                CockpitLampBank(keys: LampNames.right, annunciators: annunciators, mirrored: false)
            }
            VStack(spacing: 6) {
                CockpitLampBank(keys: LampNames.left, annunciators: annunciators, mirrored: true)
                CockpitLampBank(keys: LampNames.right, annunciators: annunciators, mirrored: false)
            }
        }
        .frame(maxWidth: .infinity)
    }
}

/// "LAST SIGNATURES" row for recent scanner objects.
struct SignatureStrip: View {
    @Environment(\.theme) private var t
    let history: [ScanPayload]
    var demo = false

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
        HStack(spacing: 18) {
            Text(demo ? L("LAST SIGNATURES · DEMO") : L("LAST SIGNATURES")).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
                .fixedSize()
            if history.isEmpty {
                Text("—").font(t.font(Q.m)).foregroundStyle(t.dim)
            }
            ForEach(Array(history.prefix(5).enumerated()), id: \.offset) { _, s in
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Image(systemName: "mappin").font(.system(size: 14)).foregroundStyle(t.dim)
                    Text(QFmt.thousands(Double(s.value))).font(t.font(22, .bold)).monospacedDigit()
                        .foregroundStyle(s.status == "unknown" ? t.dim : t.text)
                    // the PC's headline: several fits stay visible ("Salvage panel ×4 · or ROC deposit ×2")
                    Text(s.status == "unknown" ? L("unknown") : s.headline)
                        .font(t.font(Q.m - 1)).foregroundStyle(t.dim).lineLimit(1)
                }
                .fixedSize()
            }
            Spacer(minLength: 0)
        }
        .lineLimit(1)
        }
    }
}

/// Bottom "PILOT" strip shared by the public screens.
struct PilotStrip: View {
    @Environment(\.theme) private var t
    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.pageHeight) private var pageHeight
    let actor: ActorFrame?

    var body: some View {
        let v = actor?.vitals
        let st = actor?.state
        if Q.dense(pageHeight) && sizeClass != .compact {
            // 11" iPad: one line, so the page fits without scrolling
            HStack(alignment: .firstTextBaseline, spacing: 22) {
                Text(L("PILOT")).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
                line(L("Health"), pct(v?.health)); line(L("Oxygen"), pct(v?.oxygen)); line(L("Food"), pct(v?.hunger)); line(L("Water"), pct(v?.thirst))
                line(L("Pulse"), Fmt.num(v?.heartRate)); line(L("Body"), Fmt.num(v?.bodyTemperature?.current, 1) + "°")
                line("aUEC", st?.uecBalance.map { QFmt.thousands(Double($0)) } ?? "—")
                Spacer(minLength: 0)
            }
            .lineLimit(1)
            .overlay(alignment: .top) { Rectangle().fill(t.line).frame(height: 1).offset(y: -8) }
        } else {
        QSection(title: L("Pilot"), trailing: [st?.seatDisplay, st?.crewRole.map { Fmt.words($0) }].compactMap { $0 }.joined(separator: " · ")) {
            let cols = sizeClass == .compact ? 2 : 4
            HStack(alignment: .top, spacing: 26) {
                LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 22, alignment: .leading), count: cols), spacing: 12) {
                    vital(L("Health"), v?.health)
                    vital(L("Oxygen"), v?.oxygen)
                    vital(L("Food"), v?.hunger)
                    vital(L("Water"), v?.thirst)
                }
                .frame(maxWidth: sizeClass == .compact ? .infinity : 560)
                if sizeClass != .compact { small(v, st) }
            }
            if sizeClass == .compact { small(v, st) }
        }
        }
    }

    private func pct(_ g: Gauge?) -> String { g?.fraction.map { "\(Int(($0 * 100).rounded())) %" } ?? "—" }

    private func line(_ l: String, _ v: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Text(l.uppercased()).font(t.font(Q.s, .semibold)).tracking(1.2).foregroundStyle(t.dim)
            Text(v).font(t.font(Q.m, .semibold)).monospacedDigit().foregroundStyle(v.hasPrefix("—") ? t.dim : t.text)
        }
        .fixedSize()
    }

    private func vital(_ name: String, _ g: Gauge?) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(name.uppercased()).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
            HStack(alignment: .firstTextBaseline, spacing: 2) {
                Text(g?.fraction.map { "\(Int(($0 * 100).rounded()))" } ?? "—").font(t.font(Q.dense(pageHeight) ? 28 : 40, .bold)).monospacedDigit()
                    .foregroundStyle((g?.fraction ?? 1) < 0.25 ? t.caution : t.text)
                Text("%").font(t.font(Q.s)).foregroundStyle(t.dim)
            }
            QSegBar(fraction: g?.fraction, segments: 12, height: Q.dense(pageHeight) ? 6 : 9)
            if !Q.dense(pageHeight) {
                Text("\(Fmt.num(g?.current, (g?.max ?? 2) < 2 ? 1 : 0)) / \(Fmt.num(g?.max, (g?.max ?? 2) < 2 ? 1 : 0))")
                    .font(t.font(Q.s)).monospacedDigit().foregroundStyle(t.dim)
            }
        }
    }

    private func small(_ v: Vitals?, _ st: ActorState?) -> some View {
        let env = actor?.environment
        return LazyVGrid(columns: [GridItem(.adaptive(minimum: Q.dense(pageHeight) ? 92 : 110), spacing: 14, alignment: .leading)],
                         spacing: Q.dense(pageHeight) ? 6 : 12) {
            cell(L("Pulse"), Fmt.num(v?.heartRate), "bpm")
            cell(L("Body"), Fmt.num(v?.bodyTemperature?.current, 1), "°C")
            cell(L("Pressure"), Fmt.num(v?.pressure, 2), "atm")
            cell(L("Radiation"), Fmt.num(env?.ambientRadiationRate, 3), "")
            cell(L("Outside"), Fmt.num(env?.externalTemperature, 0), "°C")
            cell(L("Air"), env?.breathableAtmosphere.map { $0 ? L("BREATHABLE") : L("NOT BREATHABLE") } ?? "—", "")
            cell("aUEC", st?.uecBalance.map { QFmt.thousands(Double($0)) } ?? "—", "")
        }
    }

    private func cell(_ l: String, _ v: String, _ unit: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(l.uppercased()).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text(v).font(t.font(Q.dense(pageHeight) ? 18 : 24, .semibold)).monospacedDigit().foregroundStyle(v == "—" ? t.dim : t.text)
                    .lineLimit(1).minimumScaleFactor(0.6)
                if !unit.isEmpty { Text(unit).font(t.font(Q.s)).foregroundStyle(t.dim) }
            }
        }
    }
}

/// One pult button in the quiet style: label, key underneath; "no key bound" dashed and dim.
/// One tap = one command message; the PC presses the key once or refuses.
struct QControl: View {
    @Environment(\.theme) private var t
    let link: Link
    let button: ControlButton?
    let fallback: String
    /// Large cockpit buttons.
    var large = false

    var body: some View {
        let allowed = link.controls?.allowed ?? false
        let b = button
        let usable = allowed && (b?.bound ?? false)
        Button { if let b { link.send(action: b.action) } } label: {
            VStack(alignment: .leading, spacing: 3) {
                // the app's short label (fits three in a row); the game's full name is the accessibility label
                Text(fallback.uppercased()).font(t.font(large ? Q.m : 13, .bold)).tracking(0.6).lineLimit(1).minimumScaleFactor(0.6)
                Text(b == nil ? L("waiting for PC") : b!.bound ? b!.binding : L("not bound in game"))
                    .font(t.font(large ? 13 : 11)).foregroundStyle(t.dim).lineLimit(1).minimumScaleFactor(0.75)
            }
            .foregroundStyle(usable ? t.text : t.dim)
            .frame(maxWidth: .infinity, minHeight: large ? 72 : 44, alignment: .leading)
            .padding(.horizontal, 8)
            .overlay(alignment: .bottom) {
                Rectangle().stroke(usable ? t.accent.opacity(0.8) : t.line,
                                   style: StrokeStyle(lineWidth: usable ? 2 : 1, dash: (b?.bound ?? false) ? [] : [4, 3]))
                    .frame(height: usable ? 2 : 1)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(!usable)
        .accessibilityLabel(b?.label ?? fallback)
    }
}

/// The buttons of one catalogue group, in a given order (only whitelisted actions exist there at all).
struct QControlRow: View {
    @Environment(\.theme) private var t
    @Environment(\.pageHeight) private var pageHeight
    let link: Link
    let group: String
    let actions: [(String, String)]   // (action, fallback label)
    var columns = 2
    var large = false

    var body: some View {
        let buttons = link.controls?.groups.first { $0.name == group }?.buttons ?? []
        VStack(alignment: .leading, spacing: 8) {
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: large ? 16 : 10), count: columns), spacing: large ? 14 : 8) {
                ForEach(actions, id: \.0) { a in
                    QControl(link: link, button: buttons.first { $0.action == a.0 }, fallback: a.1, large: large)
                }
            }
            if let cat = link.controls, !cat.allowed {
                Text(L("Control is off on the PC (tray → Allow control from iPad)")).font(t.font(Q.s)).foregroundStyle(t.dim)
            } else if let r = link.lastResult, actions.contains(where: { $0.0 == r.action }) {
                Text(r.ok ? L("Sent: %@", buttons.first { $0.action == r.action }?.label ?? r.action)
                          : L("Refused: %@ — %@", buttons.first { $0.action == r.action }?.label ?? r.action, r.reason))
                    .font(t.font(Q.s, .semibold)).foregroundStyle(r.ok ? t.dim : t.caution)
            }
        }
    }
}


/// One switch with mutually exclusive positions (Scrape | Fracture | Disintegrate; Fracture | Extraction).
/// Which one is active comes from the GAME SCREEN (what the PC read), never from what was tapped.
/// Tapping another position sends exactly one key press of that position's action (one tap = one key);
/// the highlight moves only when the game screen shows the change.
struct ModeSwitch: View {
    @Environment(\.theme) private var t
    let link: Link
    @Environment(\.pageWidth) private var pageWidth
    let group: String
    /// (label, action to send, position id)
    let positions: [(String, String, String)]
    let active: String?
    var large = false
    /// position id -> caption shown instead of the key (a position with action "" cannot be tapped)
    var notes: [String: String] = [:]

    var body: some View {
        let buttons = link.controls?.groups.first { $0.name == group }?.buttons ?? []
        let allowed = link.controls?.allowed ?? false
        VStack(alignment: .leading, spacing: 6) {
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(minimum: 0), spacing: 0), count: max(1, positions.count)), spacing: 0) {
                ForEach(positions, id: \.2) { label, action, id in
                    let b = buttons.first { $0.action == action }
                    let on = active == id
                    let usable = allowed && (b?.bound ?? false) && !on && !action.isEmpty
                    Button { if usable { link.send(action: action) } } label: {
                        VStack(spacing: 2) {
                            Text(L(label).uppercased()).font(t.font(large ? (pageWidth < 600 ? 17 : Q.l) : Q.s, on ? .bold : .semibold)).tracking(1.2)
                                .lineLimit(1).minimumScaleFactor(0.7)
                            Text(on ? L("on screen") : notes[id] ?? (b == nil ? L("waiting") : b!.bound ? b!.binding : L("not bound in game")))
                                .font(t.font(large ? 13 : 11)).foregroundStyle(on ? t.bg : t.dim).lineLimit(1).minimumScaleFactor(0.75)
                        }
                        .foregroundStyle(on ? t.bg : (usable ? t.text : t.dim))
                        .frame(maxWidth: .infinity, minHeight: large ? (pageWidth < 600 ? 64 : 96) : 46)
                        .background(Rectangle().fill(on ? t.accent : .clear))
                        .overlay(Rectangle().stroke(on ? t.accent : t.line, lineWidth: 1))
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .allowsHitTesting(usable)        // not .disabled: that would grey out the active position
                    .accessibilityLabel(on ? L("%@, active in the game", label) : label)
                }
            }
            if active == nil {
                Text(L("Mode not read from the game screen yet")).font(t.font(Q.s)).foregroundStyle(t.dim)
            }
        }
    }
}
