import SwiftUI

/// IDs and constants are kept in lockstep with Android's VisualStyle.kt.
enum VisualStyle: String, CaseIterable, Identifiable {
    case flight, tactical, industrial, glass, manufacturer
    var id: String { rawValue }
    var cornerKind: String { self == .manufacturer ? "manufacturer" : self == .tactical ? "sharp" : self == .industrial ? "chamfer" : "rounded" }
    var cornerSize: CGFloat { self == .flight ? 14 : self == .tactical ? 0 : self == .industrial ? 12 : self == .glass ? 18 : 8 }
    var paddingH: CGFloat { self == .flight ? 18 : self == .tactical ? 16 : self == .industrial ? 17 : self == .glass ? 20 : 18 }
    var paddingV: CGFloat { self == .flight ? 12 : self == .tactical ? 12 : self == .industrial ? 13 : self == .glass ? 15 : 14 }
    var tracking: CGFloat { self == .flight ? 0 : self == .tactical ? 0.45 : self == .industrial ? 0.2 : self == .glass ? 0.75 : 0 }
}

/// Float sRGB keeps the Kotlin Color/lerp calculation testable without a view.
struct ThemeRGBA: Equatable {
    var r, g, b, a: Double
    init(hex: UInt32, alpha: Double = 1) { r = Double((hex >> 16) & 0xFF) / 255; g = Double((hex >> 8) & 0xFF) / 255; b = Double(hex & 0xFF) / 255; a = alpha }
    init(_ r: Double, _ g: Double, _ b: Double, _ a: Double = 1) { self.r = r; self.g = g; self.b = b; self.a = a }
    func lerp(_ to: ThemeRGBA, _ f: Double) -> ThemeRGBA { ThemeRGBA(r + (to.r-r)*f, g + (to.g-g)*f, b + (to.b-b)*f, a + (to.a-a)*f) }
    func withAlpha(_ alpha: Double) -> ThemeRGBA { ThemeRGBA(r, g, b, alpha) }
    var color: Color { Color(.sRGB, red: r, green: g, blue: b, opacity: a) }
    /// Same rounded 8-bit representation used by Compose Color.toArgb.
    var hex: UInt32 { (UInt32((r*255).rounded()) << 16) | (UInt32((g*255).rounded()) << 8) | UInt32((b*255).rounded()) }
}
struct ThemeComputedPalette: Equatable { let frameInk, manufacturerAccent, hudBg, hudPanel, hudPanelRaised, hudAccent, hudLine, hudText, hudDim, hudSafe, hudCaution, hudAlert: ThemeRGBA }
struct ThemeSpec: Equatable {
    let id, name, mood: String; let aliases, classPrefixes: [String]
    let bg, panel, line, text, dim, accent, caution, alert: ThemeRGBA
    let corner: Theme.Corner; let lineWidth, spacing: CGFloat; let design: Font.Design; let width: Font.Width; let headingWeight: Font.Weight
    let uppercase: Bool; let tracking: CGFloat; let font: String?; let slant: CGFloat; let segmented, chevrons, glow, verified: Bool
}

/// iOS port of Android UiTheme. JSON describes makers; visible colours are calculated here.
struct Theme: Identifiable, Equatable {
    enum Corner: Equatable { case sharp, chamfer(CGFloat), rounded(CGFloat) }
    let source: ThemeSpec; let style: VisualStyle; let palette: ThemeComputedPalette
    let id, name, mood: String; let aliases, classPrefixes: [String]
    let bg, panel, line, text, dim, accent, caution, alert, panelRaised, frameInk, manufacturerAccent, safe: Color
    let corner: Corner; let lineWidth, spacing, panelPaddingH, panelPaddingV: CGFloat; let design: Font.Design; let width: Font.Width; let headingWeight: Font.Weight
    let uppercaseLabels: Bool; let tracking: CGFloat; let fontName: String?; let slant: CGFloat; let segmented, chevrons, glow, verified: Bool

    init(spec: ThemeSpec, style: VisualStyle = .flight) {
        source = spec; self.style = style; let p = Self.makePalette(spec: spec, style: style); palette = p
        id = spec.id; name = spec.name; mood = spec.mood; aliases = spec.aliases; classPrefixes = spec.classPrefixes
        bg = p.hudBg.color; panel = p.hudPanel.color; line = p.hudLine.color; text = p.hudText.color; dim = p.hudDim.color; accent = p.hudAccent.color; caution = p.hudCaution.color; alert = p.hudAlert.color
        panelRaised = p.hudPanelRaised.color; frameInk = p.frameInk.color; manufacturerAccent = p.manufacturerAccent.color; safe = p.hudSafe.color
        corner = style.cornerKind == "manufacturer" ? spec.corner : (style.cornerKind == "sharp" ? .sharp : style.cornerKind == "chamfer" ? .chamfer(style.cornerSize) : .rounded(style.cornerSize))
        lineWidth = spec.lineWidth; spacing = spec.spacing; panelPaddingH = style.paddingH; panelPaddingV = style.paddingV; design = spec.design; width = spec.width; headingWeight = spec.headingWeight; uppercaseLabels = spec.uppercase; tracking = spec.tracking + style.tracking
        fontName = spec.verified ? spec.font : nil; slant = spec.verified ? spec.slant : 0; segmented = spec.verified && spec.segmented; chevrons = spec.verified && spec.chevrons; glow = spec.verified && spec.glow; verified = spec.verified
    }
    static func == (a: Theme, b: Theme) -> Bool { a.id == b.id && a.style == b.style }
    func applying(style: VisualStyle) -> Theme { Theme(spec: source, style: style) }
    static func palette(for id: String, style: VisualStyle = .flight) -> ThemeComputedPalette? { all.first(where: { $0.id == id })?.applying(style: style).palette }
    /// Android's idle cockpit lamp is the computed HUD accent, never an alarm colour.
    var lamp: Color { accent }

    /// Literal port of Theme.kt: branches, constants, interpolation and alpha are intentional.
    static func makePalette(spec: ThemeSpec, style: VisualStyle) -> ThemeComputedPalette {
        let white = ThemeRGBA(hex: 0xFFFFFF), neutral = ThemeRGBA(hex: 0x8DDCF5), amber = ThemeRGBA(hex: 0xF2A93B)
        let frame: ThemeRGBA = ["esperia": ThemeRGBA(hex: 0xD2171E), "drake": ThemeRGBA(hex: 0xE5CA4E), "anvil": ThemeRGBA(hex: 0xC09C6D), "rsi": ThemeRGBA(hex: 0xF7941D), "crusader": ThemeRGBA(hex: 0x2669B0), "misc": ThemeRGBA(hex: 0x124B6B)][spec.id] ?? spec.accent
        let manufacturer: ThemeRGBA = spec.id == "esperia" ? frame.lerp(white, 0.22) : spec.id == "rsi" ? ThemeRGBA(hex: 0x939598) : spec.id == "crusader" ? frame.lerp(white, 0.30) : spec.id == "misc" ? frame.lerp(white, 0.43) : frame
        let maker = spec.id == "default" ? neutral : manufacturer
        func surface(_ base: ThemeRGBA, _ ink: Double) -> ThemeRGBA { guard spec.id != "default" else { return base }; let grey = base.r*0.2126 + base.g*0.7152 + base.b*0.0722; return ThemeRGBA(grey, grey, grey, base.a).lerp(maker, ink).withAlpha(base.a) }
        let rawBg = style == .tactical ? ThemeRGBA(hex: 0x050A0E) : style == .industrial ? ThemeRGBA(hex: 0x0F0D09) : style == .glass ? ThemeRGBA(hex: 0x09101A) : style == .manufacturer ? spec.bg : ThemeRGBA(hex: 0x07131C)
        let rawPanel = style == .tactical ? ThemeRGBA(hex: 0x0D171E, alpha: 0.9490196078) : style == .industrial ? ThemeRGBA(hex: 0x1A1610, alpha: 0.9490196078) : style == .glass ? ThemeRGBA(hex: 0x162332, alpha: 0.8509803922) : style == .manufacturer ? spec.panel.withAlpha(0.94) : ThemeRGBA(hex: 0x0B1B28, alpha: 0.9215686275)
        let rawRaised = style == .tactical ? ThemeRGBA(hex: 0x14242E, alpha: 0.9803921569) : style == .industrial ? ThemeRGBA(hex: 0x282016, alpha: 0.9803921569) : style == .glass ? ThemeRGBA(hex: 0x223244, alpha: 0.9019607843) : style == .manufacturer ? spec.panel.lerp(spec.text, 0.08).withAlpha(0.96) : ThemeRGBA(hex: 0x122635, alpha: 0.9490196078)
        let hudBg = surface(rawBg, 0.035), hudPanel = surface(rawPanel, 0.075), hudRaised = surface(rawRaised, 0.11)
        let accent = spec.id != "default" ? maker : (style == .industrial ? maker.lerp(amber, 0.38) : style == .glass ? maker.lerp(white, 0.22) : maker)
        let line = style == .tactical ? accent.lerp(hudBg, 0.48) : style == .industrial ? accent.lerp(hudBg, 0.55) : style == .glass ? accent.lerp(hudBg, 0.66) : style == .manufacturer ? (spec.id == "default" ? spec.line : maker.lerp(hudBg, 0.53)) : (spec.id == "default" ? ThemeRGBA(hex: 0x3D718A) : accent.lerp(hudBg, 0.58))
        let text = style == .industrial ? ThemeRGBA(hex: 0xF5EEE2) : style == .glass ? ThemeRGBA(hex: 0xF4F7FB) : style == .manufacturer ? spec.text : ThemeRGBA(hex: 0xF2F5F7)
        let dim = style == .tactical ? ThemeRGBA(hex: 0x78909D) : style == .industrial ? ThemeRGBA(hex: 0xA6987C) : style == .glass ? ThemeRGBA(hex: 0xA2AFC0) : style == .manufacturer ? spec.dim : ThemeRGBA(hex: 0x96A3AE)
        return ThemeComputedPalette(frameInk: frame, manufacturerAccent: manufacturer, hudBg: hudBg, hudPanel: hudPanel, hudPanelRaised: hudRaised, hudAccent: accent, hudLine: line, hudText: text, hudDim: dim, hudSafe: ThemeRGBA(hex: 0x59E1AD), hudCaution: ThemeRGBA(hex: 0xF4BB43), hudAlert: ThemeRGBA(hex: 0xEA3E3A))
    }
}
extension Color { init(hex: UInt32) { self.init(.sRGB, red: Double((hex >> 16) & 0xFF)/255, green: Double((hex >> 8) & 0xFF)/255, blue: Double(hex & 0xFF)/255, opacity: 1) } }
extension Theme {
    static let fallback = Theme(spec: ThemeSpec(id: "default", name: "Default", mood: "Neutral graphite, quiet", aliases: [], classPrefixes: [], bg: ThemeRGBA(hex: 0x101214), panel: ThemeRGBA(hex: 0x171A1D), line: ThemeRGBA(hex: 0x2C3136), text: ThemeRGBA(hex: 0xECECEC), dim: ThemeRGBA(hex: 0x8D949B), accent: ThemeRGBA(hex: 0xA9C7E3), caution: ThemeRGBA(hex: 0xF2C14E), alert: ThemeRGBA(hex: 0xFF6B5E), corner: .rounded(8), lineWidth: 1, spacing: 14, design: .default, width: .standard, headingWeight: .semibold, uppercase: true, tracking: 1.2, font: nil, slant: 0, segmented: false, chevrons: false, glow: false, verified: false))
    static let all: [Theme] = { guard let u = Bundle.main.url(forResource: "themes", withExtension: "json"), let d = try? Data(contentsOf: u), let f = try? JSONDecoder().decode(ThemeFile.self, from: d) else { return [fallback] }; let x = f.themes.map { Theme(spec: $0.spec) }; return x.isEmpty ? [fallback] : x }()
    static func byID(_ id: String) -> Theme? { all.first { $0.id == id } }
    static func forVehicle(manufacturer: String?, className: String?) -> Theme { let m = (manufacturer ?? "").lowercased(); if !m.isEmpty, let t = all.first(where: { $0.aliases.contains { m.contains($0) } }) { return t }; let c = (className ?? "").uppercased(); if !c.isEmpty, let t = all.first(where: { $0.classPrefixes.contains { c.hasPrefix($0) } }) { return t }; return fallback }
    func font(_ size: CGFloat, _ weight: Font.Weight? = nil, heading: Bool = false) -> Font { if let name = fontName { return .custom(name, size: size).weight(weight ?? (heading ? headingWeight : .medium)) }; return .system(size: size, weight: weight ?? (heading ? headingWeight : .regular), design: .default) }
    func label(_ s: String) -> String { uppercaseLabels ? s.uppercased() : s }
}
struct ThemedFrame: Shape { let corner: Theme.Corner; func path(in r: CGRect) -> Path { switch corner { case .sharp: return Path(r); case .rounded(let q): return Path(roundedRect: r, cornerRadius: q); case .chamfer(let q): let c = min(q, min(r.width, r.height)/2); var p = Path(); p.move(to: CGPoint(x:r.minX+c,y:r.minY)); p.addLine(to: CGPoint(x:r.maxX,y:r.minY)); p.addLine(to: CGPoint(x:r.maxX,y:r.maxY-c)); p.addLine(to: CGPoint(x:r.maxX-c,y:r.maxY)); p.addLine(to: CGPoint(x:r.minX,y:r.maxY)); p.addLine(to: CGPoint(x:r.minX,y:r.minY+c)); p.closeSubpath(); return p } } }
private struct ThemeKey: EnvironmentKey { static let defaultValue = Theme.fallback }
extension EnvironmentValues {
    var theme: Theme {
        get { self[ThemeKey.self] }
        set { self[ThemeKey.self] = newValue }
    }
}
struct ThemeFile: Decodable { let version: Int; let themes: [ThemeEntry] }
struct ThemeEntry: Decodable {
    struct CornerSpec: Decodable { let kind: String; let size: Double }
    let id, name, mood: String; let aliases: [String]; let class_prefixes: [String]; let bg, panel, line, text, dim, accent, caution, alert: String; let corner: CornerSpec; let line_width, spacing: Double; let design, width, weight: String; let uppercase: Bool; let tracking: Double; let font: String?; let slant: Double; let segmented, chevrons, glow, verified: Bool
    private static func color(_ s: String) -> ThemeRGBA { ThemeRGBA(hex: UInt32(s.dropFirst(), radix: 16) ?? 0) }
    var spec: ThemeSpec { let c: Theme.Corner = corner.kind == "sharp" ? .sharp : corner.kind == "chamfer" ? .chamfer(CGFloat(corner.size)) : .rounded(CGFloat(corner.size)); let d: Font.Design = ["rounded": .rounded, "monospaced": .monospaced, "serif": .serif][design] ?? .default; let w: Font.Width = ["condensed": .condensed, "expanded": .expanded, "compressed": .compressed][width] ?? .standard; let wt: Font.Weight = ["ultraLight": .ultraLight, "thin": .thin, "light": .light, "regular": .regular, "medium": .medium, "semibold": .semibold, "bold": .bold, "heavy": .heavy, "black": .black][weight] ?? .semibold; return ThemeSpec(id:id,name:name,mood:mood,aliases:aliases,classPrefixes:class_prefixes,bg:Self.color(bg),panel:Self.color(panel),line:Self.color(line),text:Self.color(text),dim:Self.color(dim),accent:Self.color(accent),caution:Self.color(caution),alert:Self.color(alert),corner:c,lineWidth:CGFloat(line_width),spacing:CGFloat(spacing),design:d,width:w,headingWeight:wt,uppercase:uppercase,tracking:CGFloat(tracking),font:font,slant:CGFloat(slant),segmented:segmented,chevrons:chevrons,glow:glow,verified:verified) }
}
