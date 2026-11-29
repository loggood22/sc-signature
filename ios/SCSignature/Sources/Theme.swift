import SwiftUI

/// All visual tokens of one dashboard theme. A new theme = one entry in `Theme.all`.
///
/// The palettes and shapes belong to this project and are only *inspired* by each manufacturer's
/// brand mood (see README). Optional Fankit assets (logo, font) are layered on
/// top at runtime from the `fankit` folder; nothing of CIG's ships in the repo.
struct Theme: Identifiable, Equatable {
    enum Corner: Equatable { case sharp, chamfer(CGFloat), rounded(CGFloat) }

    let id: String              // stable key, also the Fankit file name (manufacturers/<id>.png)
    let name: String            // manufacturer name as text
    let mood: String            // one line, shown in Settings
    let aliases: [String]       // substrings of telemetry `manufacturer`
    let classPrefixes: [String] // prefixes of telemetry `class_name` (e.g. "DRAK_")

    // colours
    let bg: Color
    let panel: Color
    let line: Color
    let text: Color
    let dim: Color
    let accent: Color
    let caution: Color          // MINOR states — always also told apart by word and shape
    let alert: Color            // MAJOR states — always also told apart by word and shape

    // shape and type
    let corner: Corner
    let lineWidth: CGFloat
    let spacing: CGFloat        // density: smaller = denser
    let design: Font.Design
    let width: Font.Width
    let headingWeight: Font.Weight
    let uppercaseLabels: Bool
    let tracking: CGFloat

    // Cockpit-derived styling (tuned from screenshots of the owner's own ships; others keep defaults)
    var fontName: String? = nil      // bundled OFL font family, e.g. "Quicksand"
    var slant: CGFloat = 0           // parallelogram skew of tags/annunciators (0 = upright)
    var segmented = false            // gauges drawn as separate segments
    var chevrons = false             // «» accents on panel titles
    var glow = false                 // soft neon glow on accent lines
    var verified = false             // true = palette and shapes checked against the real cockpit

    /// Idle cockpit-lamp light measured from the owner's ships; it is not an alarm colour.
    var lamp: Color {
        switch id {
        case "esperia": return Color(hex: 0xF04A3E)
        case "drake": return Color(hex: 0xF2B43F)
        case "anvil": return Color(hex: 0x59D49A)
        case "rsi": return Color(hex: 0x8DDCF5)
        case "crusader": return Color(hex: 0x4F86E8)
        case "misc": return Color(hex: 0xA8ADB3)
        default: return accent
        }
    }

    static func == (a: Theme, b: Theme) -> Bool { a.id == b.id }
}

extension Color {
    init(hex: UInt32) {
        self.init(.sRGB,
                  red: Double((hex >> 16) & 0xFF) / 255,
                  green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255, opacity: 1)
    }
}

extension Theme {
    /// All themes come from `shared/themes.json` (the same file the Android app and the web page use).
    /// Cockpit styling (font, slant, segments, chevrons, glow) is only in entries marked `verified`
    /// against a real cockpit screenshot; every other theme keeps it off.
    static let all: [Theme] = {
        guard let url = Bundle.main.url(forResource: "themes", withExtension: "json"),
              let data = try? Data(contentsOf: url),
              let file = try? JSONDecoder().decode(ThemeFile.self, from: data) else { return [fallback] }
        let list = file.themes.map { $0.theme }
        return list.isEmpty ? [fallback] : list
    }()

    static let fallback = Theme(id: "default", name: "Default", mood: "Neutral graphite, quiet", aliases: [], classPrefixes: [],
                                bg: Color(hex: 0x101214), panel: Color(hex: 0x171A1D), line: Color(hex: 0x2C3136),
                                text: Color(hex: 0xECECEC), dim: Color(hex: 0x8D949B), accent: Color(hex: 0xA9C7E3),
                                caution: Color(hex: 0xF2C14E), alert: Color(hex: 0xFF6B5E), corner: .rounded(8),
                                lineWidth: 1, spacing: 14, design: .default, width: .standard, headingWeight: .semibold,
                                uppercaseLabels: true, tracking: 1.2)

    static func byID(_ id: String) -> Theme? { all.first { $0.id == id } }

    /// Theme for a telemetry vehicle: by manufacturer text first, then by class-name prefix.
    static func forVehicle(manufacturer: String?, className: String?) -> Theme {
        let m = (manufacturer ?? "").lowercased()
        if !m.isEmpty, let t = all.first(where: { t in t.aliases.contains { m.contains($0) } }) {
            return t
        }
        let c = (className ?? "").uppercased()
        if !c.isEmpty, let t = all.first(where: { t in t.classPrefixes.contains { c.hasPrefix($0) } }) {
            return t
        }
        return fallback
    }

    // MARK: fonts

    func font(_ size: CGFloat, _ weight: Font.Weight? = nil, heading: Bool = false) -> Font {
        if let name = fontName {
            return .custom(name, size: size).weight(weight ?? (heading ? headingWeight : .medium))
        }
        return .system(size: size, weight: weight ?? (heading ? headingWeight : .regular), design: design).width(width)
    }

    func label(_ s: String) -> String { uppercaseLabels ? s.uppercased() : s }
}

/// Panel outline in the theme's corner style.
struct ThemedFrame: Shape {
    let corner: Theme.Corner
    func path(in r: CGRect) -> Path {
        switch corner {
        case .sharp:
            return Path(r)
        case .rounded(let radius):
            return Path(roundedRect: r, cornerRadius: radius)
        case .chamfer(let chamfer):
            let c = min(chamfer, min(r.width, r.height) / 2)
            var p = Path()
            p.move(to: CGPoint(x: r.minX + c, y: r.minY))
            p.addLine(to: CGPoint(x: r.maxX, y: r.minY))
            p.addLine(to: CGPoint(x: r.maxX, y: r.maxY - c))
            p.addLine(to: CGPoint(x: r.maxX - c, y: r.maxY))
            p.addLine(to: CGPoint(x: r.minX, y: r.maxY))
            p.addLine(to: CGPoint(x: r.minX, y: r.minY + c))
            p.closeSubpath()
            return p
        }
    }
}

private struct ThemeKey: EnvironmentKey { static let defaultValue = Theme.fallback }
extension EnvironmentValues {
    var theme: Theme {
        get { self[ThemeKey.self] }
        set { self[ThemeKey.self] = newValue }
    }
}


// MARK: - shared/themes.json

struct ThemeFile: Decodable {
    let version: Int
    let themes: [ThemeEntry]
}

struct ThemeEntry: Decodable {
    struct CornerSpec: Decodable { let kind: String; let size: Double }
    let id: String, name: String, mood: String
    let aliases: [String]
    let class_prefixes: [String]
    let bg: String, panel: String, line: String, text: String, dim: String, accent: String, caution: String, alert: String
    let corner: CornerSpec
    let line_width: Double, spacing: Double
    let design: String, width: String, weight: String
    let uppercase: Bool
    let tracking: Double
    let font: String?
    let slant: Double
    let segmented: Bool, chevrons: Bool, glow: Bool, verified: Bool

    static func color(_ s: String) -> Color { Color(hex: UInt32(s.dropFirst(), radix: 16) ?? 0) }

    var theme: Theme {
        let c: Theme.Corner = corner.kind == "sharp" ? .sharp
            : corner.kind == "chamfer" ? .chamfer(CGFloat(corner.size)) : .rounded(CGFloat(corner.size))
        let d: Font.Design = ["rounded": .rounded, "monospaced": .monospaced, "serif": .serif][design] ?? .default
        let w: Font.Width = ["condensed": .condensed, "expanded": .expanded, "compressed": .compressed][width] ?? .standard
        let wt: Font.Weight = ["ultraLight": .ultraLight, "thin": .thin, "light": .light, "regular": .regular, "medium": .medium,
                               "semibold": .semibold, "bold": .bold, "heavy": .heavy, "black": .black][weight] ?? .semibold
        var t = Theme(id: id, name: name, mood: mood, aliases: aliases, classPrefixes: class_prefixes,
                      bg: Self.color(bg), panel: Self.color(panel), line: Self.color(line), text: Self.color(text),
                      dim: Self.color(dim), accent: Self.color(accent), caution: Self.color(caution), alert: Self.color(alert),
                      corner: c, lineWidth: CGFloat(line_width), spacing: CGFloat(spacing), design: d, width: w,
                      headingWeight: wt, uppercaseLabels: uppercase, tracking: CGFloat(tracking))
        // cockpit styling only for themes checked against a real cockpit (the others stay as they were)
        if verified {
            t.fontName = font
            t.slant = CGFloat(slant)
            t.segmented = segmented
            t.chevrons = chevrons
            t.glow = glow
            t.verified = true
        }
        return t
    }
}
