import SwiftUI

/// A framed block with a small title, in the theme's corner style.
struct Panel<Content: View>: View {
    @Environment(\.theme) private var t
    let title: String
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: t.spacing * 0.7) {
            HStack(spacing: 8) {
                if t.chevrons { Text("»").font(t.font(13, .bold)).foregroundStyle(t.accent) }
                Text(t.label(title))
                    .font(t.font(12, .semibold, heading: true))
                    .tracking(t.tracking)
                    .foregroundStyle(t.chevrons ? t.text : t.dim)
                if t.chevrons {
                    Slanted(skew: 6).fill(t.accent.opacity(0.55)).frame(height: 3).frame(maxWidth: 120)
                }
            }
            content
        }
        // Fill the row when a parent row asks for equal heights (fixedSize row); natural height elsewhere.
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .instrumentPanel(t)
    }
}

extension View {
    /// Shared manufacturer-specific surface and outline for dashboard instrument groups.
    func instrumentPanel(_ t: Theme) -> some View {
        self
            .padding(.horizontal, t.panelPaddingH)
            .padding(.vertical, t.panelPaddingV)
            .frame(maxWidth: .infinity, alignment: .topLeading)
            .background(InstrumentFrame(theme: t).opacity(t.glow ? 0.82 : 1))
            .shadow(color: t.glow ? t.accent.opacity(0.25) : .clear, radius: t.glow ? 6 : 0)
    }
}

/// Android InstrumentFrame.kt port.  Marks live on the panel edge, never in its text area.
private struct InstrumentFrame: View {
    let theme: Theme
    var body: some View {
        Canvas { context, size in
            let w = size.width, h = size.height, u: CGFloat = 1
            var frame = Path()
            switch theme.id {
            case "esperia":
                frame.move(to: .init(x: 0, y: 18*u)); frame.addLine(to: .init(x: 18*u, y: 0)); frame.addLine(to: .init(x: w-42*u, y: 0)); frame.addLine(to: .init(x: w-32*u, y: 5*u)); frame.addLine(to: .init(x: w-10*u, y: 5*u)); frame.addLine(to: .init(x: w, y: 15*u)); frame.addLine(to: .init(x: w, y: h-19*u)); frame.addLine(to: .init(x: w-21*u, y: h)); frame.addLine(to: .init(x: 8*u, y: h)); frame.addLine(to: .init(x: 0, y: h-8*u))
            case "drake":
                frame.move(to: .init(x: 5*u, y: 0)); frame.addLine(to: .init(x: w-5*u, y: 0)); frame.addLine(to: .init(x: w, y: 5*u)); frame.addLine(to: .init(x: w, y: h-5*u)); frame.addLine(to: .init(x: w-5*u, y: h)); frame.addLine(to: .init(x: 5*u, y: h)); frame.addLine(to: .init(x: 0, y: h-5*u)); frame.addLine(to: .init(x: 0, y: 5*u))
            case "anvil":
                frame.move(to: .zero); frame.addLine(to: .init(x: w-12*u, y: 0)); frame.addLine(to: .init(x: w-12*u, y: 4*u)); frame.addLine(to: .init(x: w, y: 4*u)); frame.addLine(to: .init(x: w, y: h)); frame.addLine(to: .init(x: 12*u, y: h)); frame.addLine(to: .init(x: 12*u, y: h-4*u)); frame.addLine(to: .init(x: 0, y: h-4*u))
            case "rsi": frame = ThemedFrame(corner: .rounded(8)).path(in: .init(origin: .zero, size: size))
            case "crusader":
                frame.move(to: .init(x: 0, y: 3*u)); frame.addLine(to: .init(x: w-39*u, y: 3*u)); frame.addLine(to: .init(x: w-24*u, y: 0)); frame.addLine(to: .init(x: w, y: 0)); frame.addLine(to: .init(x: w, y: h-10*u)); frame.addLine(to: .init(x: w-27*u, y: h)); frame.addLine(to: .init(x: 0, y: h))
            default: frame = Path(.init(origin: .zero, size: size))
            }
            frame.closeSubpath()
            context.fill(frame, with: .color(theme.panel))
            let border = theme.frameInk.opacity((theme.id == "drake" || theme.id == "misc") ? 0.72 : 0.48)
            if theme.id != "default" { context.stroke(frame, with: .color(border), lineWidth: u) }
            func stroke(_ points: [CGPoint], _ color: Color, _ width: CGFloat) { var p = Path(); p.move(to: points[0]); for point in points.dropFirst() { p.addLine(to: point) }; context.stroke(p, with: .color(color), lineWidth: width) }
            switch theme.id {
            case "esperia": stroke([.init(x: u,y:19*u),.init(x:18*u,y:2*u),.init(x:52*u,y:2*u)], theme.accent, 2*u); stroke([.init(x:w-32*u,y:h-2*u),.init(x:w-4*u,y:h-26*u)], border, 2*u)
            case "drake":
                for i in 0..<5 { let x = w-(14+CGFloat(i)*6)*u; stroke([.init(x:x,y:2*u),.init(x:x-3*u,y:6*u)], theme.accent.opacity(0.72), 2*u) }
                for x in [5*u,w-5*u] { context.fill(Path(ellipseIn: .init(x:x-1.7*u,y:h-5*u-1.7*u,width:3.4*u,height:3.4*u)), with: .color(border)) }
            case "anvil":
                for x in [3*u,w-3*u] { let sign: CGFloat = x < w/2 ? 1 : -1; let y: CGFloat = sign > 0 ? 3*u : h-3*u; stroke([.init(x:x,y:y),.init(x:x+sign*20*u,y:y)], theme.accent, 2*u); stroke([.init(x:x,y:y),.init(x:x,y:y+sign*9*u)], theme.accent, 2*u) }
            case "rsi": stroke([.init(x:12*u,y:3*u),.init(x:w-12*u,y:3*u)], border, u); stroke([.init(x:14*u,y:3*u),.init(x:46*u,y:3*u)], theme.frameInk, 2*u)
            case "crusader": stroke([.init(x:w-41*u,y:h-2*u),.init(x:w-2*u,y:h-16*u)], theme.accent, 2*u); stroke([.init(x:w-51*u,y:h-2*u),.init(x:w-2*u,y:h-20*u)], border, u)
            case "misc": stroke([.init(x:4*u,y:3*u),.init(x:4*u,y:h-3*u)], border, 1.5*u); for i in 0..<3 { let y = h-(7+CGFloat(i)*4)*u; stroke([.init(x:w-11*u,y:y),.init(x:w-4*u,y:y)], border, u) }
            default: stroke([.zero,.init(x:w,y:0)], theme.line, u); stroke([.zero,.init(x:34*u,y:0)], theme.accent, 3*u)
            }
        }
    }
}

/// Parallelogram: the slanted tag/chip shape (skew in points; 0 = rectangle).
/// Positive skew leans "/", negative leans "\" (the left stack of the Gatac annunciators).
struct Slanted: Shape {
    var skew: CGFloat
    func path(in r: CGRect) -> Path {
        var p = Path()
        if skew < 0 {
            let s = -skew
            p.move(to: CGPoint(x: r.minX, y: r.minY))
            p.addLine(to: CGPoint(x: r.maxX - s, y: r.minY))
            p.addLine(to: CGPoint(x: r.maxX, y: r.maxY))
            p.addLine(to: CGPoint(x: r.minX + s, y: r.maxY))
            p.closeSubpath()
            return p
        }
        p.move(to: CGPoint(x: r.minX + skew, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX - skew, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX, y: r.maxY))
        p.closeSubpath()
        return p
    }
}

/// Bar made of separate slanted segments (Gatac-style power bars); empty segments are outlines.
struct SegmentBar: View {
    @Environment(\.theme) private var t
    let fraction: Double?
    var segments = 16
    var low = false

    var body: some View {
        GeometryReader { geo in
            let n = segments
            let gap: CGFloat = 3
            let w = (geo.size.width - gap * CGFloat(n - 1)) / CGFloat(n)
            let filled = Int(((fraction ?? 0) * Double(n)).rounded(.up))
            HStack(spacing: gap) {
                ForEach(0 ..< n, id: \.self) { i in
                    let on = fraction != nil && i < filled
                    Slanted(skew: min(4, w / 3))
                        .fill(on ? (low ? t.caution : t.accent) : Color.clear)
                        .overlay(Slanted(skew: min(4, w / 3)).stroke(on ? Color.clear : t.line, lineWidth: 1))
                        .frame(width: w)
                }
            }
        }
    }
}

/// Big number with a label and unit.
struct Readout: View {
    @Environment(\.theme) private var t
    let label: String
    let value: String
    var unit: String = ""
    var size: CGFloat = 34

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(t.label(label)).font(t.font(11)).tracking(t.tracking * 0.6).foregroundStyle(t.dim)
                .lineLimit(1).minimumScaleFactor(0.6)
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text(value)
                    .font(t.font(size, t.headingWeight, heading: true))
                    .monospacedDigit()
                    .foregroundStyle(t.text)
                    .lineLimit(1).minimumScaleFactor(0.5)
                if !unit.isEmpty { Text(unit).font(t.font(13)).foregroundStyle(t.dim) }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Horizontal bar for a 0…1 fraction, with the value as text (never colour-only).
struct GaugeBar: View {
    @Environment(\.theme) private var t
    let label: String
    let fraction: Double?
    let valueText: String
    var lowAt: Double = 0.15

    var body: some View {
        let low = (fraction ?? 1) < lowAt
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(t.label(label)).font(t.font(12)).tracking(t.tracking * 0.6).foregroundStyle(t.dim)
                Spacer()
                if low { Text(t.label(L("low"))).font(t.font(11, .bold)).foregroundStyle(t.caution) }
                Text(valueText).font(t.font(15, .semibold)).monospacedDigit().foregroundStyle(t.text)
            }
            if t.segmented {
                SegmentBar(fraction: fraction, low: low).frame(height: 12)
            } else {
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    ThemedFrame(corner: barCorner).stroke(t.line, lineWidth: t.lineWidth)
                    ThemedFrame(corner: barCorner)
                        .fill(low ? t.caution : t.accent)
                        .frame(width: max(0, geo.size.width * (fraction ?? 0)))
                    if low {  // low level also gets a hatch pattern, not just another colour
                        Hatch().stroke(t.bg.opacity(0.7), lineWidth: 1.5)
                            .frame(width: max(0, geo.size.width * (fraction ?? 0)))
                            .clipShape(ThemedFrame(corner: barCorner))
                    }
                }
            }
            .frame(height: 10)
            .animation(.linear(duration: 0.12), value: fraction)
            }
        }
    }

    private var barCorner: Theme.Corner {
        switch t.corner {
        case .rounded(let r): return .rounded(min(r, 5))
        case .chamfer(let c): return .chamfer(min(c, 5))
        case .sharp: return .sharp
        }
    }
}

struct Hatch: Shape {
    func path(in r: CGRect) -> Path {
        var p = Path()
        var x = r.minX - r.height
        while x < r.maxX {
            p.move(to: CGPoint(x: x, y: r.maxY))
            p.addLine(to: CGPoint(x: x + r.height, y: r.minY))
            x += 6
        }
        return p
    }
}

/// ON / OFF with a filled or empty square plus the word.
struct OnOff: View {
    @Environment(\.theme) private var t
    let label: String
    let on: Bool?

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: on == true ? "square.fill" : on == false ? "square" : "square.dashed")
                .font(.system(size: 12)).foregroundStyle(on == true ? t.accent : t.dim)
            Text(label).font(t.font(14)).foregroundStyle(on == false ? t.dim : t.text)
            Spacer(minLength: 4)
            Text(on == true ? L("ON") : on == false ? L("OFF") : "—")
                .font(t.font(12, .bold)).monospacedDigit().foregroundStyle(on == true ? t.text : t.dim)
        }
    }
}

/// Annunciator: state is told by WORD and SHAPE (border, fill, size, icon), colour is only a third cue.
struct AnnunciatorChip: View {
    @Environment(\.theme) private var t
    let name: String
    let state: String?

    private enum Level { case unknown, off, nominal, minor, major }

    private var level: Level {
        switch state ?? "" {
        case "OFF": return .off
        case "NOMINAL": return .nominal
        case "MINOR_ON", "MINOR_FLASHING": return .minor
        case "MAJOR_ON", "MAJOR_FLASHING": return .major
        default: return .unknown
        }
    }

    private var flashing: Bool { (state ?? "").hasSuffix("FLASHING") }

    private var word: String {
        switch level {
        case .unknown: return "—"
        case .off: return L("OFF")
        case .nominal: return L("OK")
        case .minor: return flashing ? L("MINOR · FLASH") : L("MINOR")
        case .major: return flashing ? L("MAJOR · FLASH") : L("MAJOR")
        }
    }

    var body: some View {
        TimelineView(.periodic(from: .now, by: 0.5)) { ctx in
            let blinkOff = flashing && Int(ctx.date.timeIntervalSince1970 * 2) % 2 == 0
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    if level == .major {
                        Image(systemName: "exclamationmark.octagon.fill").font(.system(size: 16, weight: .bold))
                    } else if level == .minor {
                        Image(systemName: "exclamationmark.triangle").font(.system(size: 13, weight: .semibold))
                    }
                    Text(name.uppercased())
                        .font(t.font(level == .major ? 20 : 16, .bold, heading: true))
                        .tracking(1)
                }
                Text(word).font(t.font(level == .major ? 13 : 11, .semibold)).monospacedDigit()
            }
            .foregroundStyle(foreground)
            .padding(.horizontal, 10).padding(.vertical, level == .major ? 10 : 7)
            .frame(maxWidth: .infinity, minHeight: 58, alignment: .leading)
            .padding(.horizontal, t.slant > 0 ? t.slant * 0.6 : 0)
            .background(chipShape.fill(level == .major ? t.alert : t.panel))
            .overlay(border)
            .opacity(blinkOff ? 0.6 : 1)  // flashing stays readable
        }
    }

    private var foreground: Color {
        switch level {
        case .major: return t.bg
        case .minor: return t.caution
        case .off, .unknown: return t.dim
        case .nominal: return t.text
        }
    }

    private var chipShape: AnyShape {
        t.slant > 0 ? AnyShape(Slanted(skew: t.slant)) : AnyShape(ThemedFrame(corner: t.corner))
    }

    @ViewBuilder private var border: some View {
        let shape = chipShape
        switch level {
        case .off, .unknown:
            shape.stroke(t.line, style: StrokeStyle(lineWidth: t.lineWidth, dash: [4, 4]))
        case .nominal:
            shape.stroke(t.line, lineWidth: t.lineWidth)
        case .minor:
            shape.stroke(t.caution, lineWidth: max(2, t.lineWidth * 2))
        case .major:
            shape.stroke(t.text, lineWidth: 3.5)
        }
    }
}

/// Small key–value line.
struct KV: View {
    @Environment(\.theme) private var t
    let key: String
    let value: String

    var body: some View {
        HStack {
            Text(key).font(t.font(14)).foregroundStyle(t.dim)
            Spacer(minLength: 8)
            Text(value).font(t.font(15, .semibold)).monospacedDigit().foregroundStyle(t.text).lineLimit(1)
        }
    }
}


/// Non-lazy grid for short lists (lazy grids may skip cells when rendered off-screen).
struct ColumnsGrid<Item, Cell: View>: View {
    let items: [Item]
    var columns: Int = 2
    var spacing: CGFloat = 8
    @ViewBuilder var cell: (Item) -> Cell

    var body: some View {
        let rows = stride(from: 0, to: items.count, by: columns).map { Array(items[$0 ..< min($0 + columns, items.count)]) }
        Grid(alignment: .leading, horizontalSpacing: spacing * 2, verticalSpacing: spacing) {
            ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                GridRow {
                    ForEach(Array(row.enumerated()), id: \.offset) { _, item in cell(item) }
                    if row.count < columns { ForEach(0 ..< (columns - row.count), id: \.self) { _ in Color.clear.frame(height: 1) } }
                }
            }
        }
    }
}
