import SwiftUI
import UIKit

/// Full-window warning. It is installed last in RootView, ignores the safe area and never handles touches.
struct MasterCautionOverlay: View {
    let annunciators: [String: String]?
    let enabled: Bool
    let blinkingEnabled: Bool
    let colorStyle: String
    let shipAccent: Color

    init(annunciators: [String: String]?, enabled: Bool, blinkingEnabled: Bool,
         colorStyle: String = "red", shipAccent: Color = Color(hex: 0xA9C7E3)) {
        self.annunciators = annunciators
        self.enabled = enabled
        self.blinkingEnabled = blinkingEnabled
        self.colorStyle = colorStyle
        self.shipAccent = shipAccent
    }

    private var presentation: MasterCautionPresentation? {
        enabled ? MasterCautionModel.presentation(for: annunciators) : nil
    }

    var body: some View {
        if let presentation {
            TimelineView(.animation(minimumInterval: 1.0 / 6.0, paused: !blinkingEnabled || !presentation.flashes)) { timeline in
                let visible = !blinkingEnabled || !presentation.flashes || Self.flashIsOn(at: timeline.date)
                MasterCautionFrame(presentation: presentation, label: L(Self.labelKey(for: presentation.annunciator)),
                                   colorStyle: colorStyle, shipAccent: shipAccent)
                    .opacity(visible ? 1 : 0.12)
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(L(Self.labelKey(for: presentation.annunciator)))
            .allowsHitTesting(false)
            .ignoresSafeArea()
        }
    }

    /// Three on/off cycles each second (owner 23.11), state change every ~167 ms — the 3 Hz ceiling.
    static func flashIsOn(at date: Date) -> Bool {
        Int(date.timeIntervalSinceReferenceDate * 6).isMultiple(of: 2)
    }

    static func labelKey(for annunciator: String) -> String {
        switch annunciator {
        case "prox": return "PROXIMITY"
        case "misl": return "MISSILE"
        case "hit": return "HIT"
        case "shld": return "SHIELDS"
        case "pwr": return "POWER"
        case "wpn": return "WEAPONS"
        case "thr": return "THRUSTERS"
        case "cool": return "COOLING"
        case "qdrv": return "QUANTUM DRIVE"
        case "radr": return "RADAR"
        default: return annunciator.uppercased()
        }
    }
}

private struct MasterCautionFrame: View {
    let presentation: MasterCautionPresentation
    let label: String
    let colorStyle: String
    let shipAccent: Color

    private var color: Color {
        colorStyle == "ship" ? shipAccent : Color(hex: MasterCautionModel.palette(colorStyle).main)
    }

    var body: some View {
        GeometryReader { geometry in
            let thickness = PhysicalLength.points(millimeters: presentation.thicknessMillimeters)
            ZStack(alignment: .top) {
                CautionBorder(pattern: presentation.pattern, color: color, thickness: thickness)
                HStack(spacing: 14) {
                    ThreatIcon(kind: presentation.annunciator, color: color).frame(width: 30, height: 30)
                    Text(label)
                        .font(.system(size: presentation.labelPoints, weight: .black, design: .rounded))
                        .tracking(2.2)
                        .foregroundStyle(color)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                }
                .padding(.horizontal, max(18, thickness * 1.5)).padding(.vertical, 9)
                .background(Color(hex: 0x111820))
                .overlay { Rectangle().stroke(color, lineWidth: 2) }
                .frame(maxWidth: min(geometry.size.height * 0.58, geometry.size.width - 4))
            }
        }
    }
}

private struct CautionBorder: View {
    let pattern: MasterCautionPattern
    let color: Color
    let thickness: CGFloat

    var body: some View {
        Canvas { context, size in
            var border = Path(CGRect(origin: .zero, size: size))
            let innerRect = CGRect(origin: .zero, size: size).insetBy(dx: thickness, dy: thickness)
            if innerRect.width > 0, innerRect.height > 0 { border.addRect(innerRect) }
            context.fill(border, with: .color(color), style: FillStyle(eoFill: true))

            if pattern == .zebra {
                context.clip(to: border, style: FillStyle(eoFill: true))
                let spacing = max(12, thickness * 0.95)
                let stripeWidth = max(5, thickness * 0.34)
                var x = -size.height
                while x < size.width + size.height {
                    var stripe = Path()
                    stripe.move(to: CGPoint(x: x, y: size.height))
                    stripe.addLine(to: CGPoint(x: x + size.height, y: 0))
                    context.stroke(stripe, with: .color(Color(hex: 0x111820)), lineWidth: stripeWidth)
                    x += spacing
                }
            } else {
                let corner = max(42, thickness * 4)
                let line = max(thickness + 2, thickness * 1.65)
                var corners = Path()
                corners.move(to: CGPoint(x: 0, y: corner)); corners.addLine(to: .zero); corners.addLine(to: CGPoint(x: corner, y: 0))
                corners.move(to: CGPoint(x: size.width - corner, y: 0)); corners.addLine(to: CGPoint(x: size.width, y: 0)); corners.addLine(to: CGPoint(x: size.width, y: corner))
                corners.move(to: CGPoint(x: size.width, y: size.height - corner)); corners.addLine(to: CGPoint(x: size.width, y: size.height)); corners.addLine(to: CGPoint(x: size.width - corner, y: size.height))
                corners.move(to: CGPoint(x: corner, y: size.height)); corners.addLine(to: CGPoint(x: 0, y: size.height)); corners.addLine(to: CGPoint(x: 0, y: size.height - corner))
                context.stroke(corners, with: .color(color), lineWidth: line)
            }
        }
    }
}

private struct ThreatIcon: View {
    let kind: String
    let color: Color

    var body: some View {
        Canvas { context, size in
            let s = min(size.width, size.height)
            let width = max(2, s * 0.08)
            if kind == "shld" {
                var shield = Path()
                shield.move(to: CGPoint(x: s * 0.50, y: s * 0.08)); shield.addLine(to: CGPoint(x: s * 0.86, y: s * 0.23))
                shield.addLine(to: CGPoint(x: s * 0.80, y: s * 0.66)); shield.addLine(to: CGPoint(x: s * 0.50, y: s * 0.91))
                shield.addLine(to: CGPoint(x: s * 0.20, y: s * 0.66)); shield.addLine(to: CGPoint(x: s * 0.14, y: s * 0.23))
                shield.closeSubpath()
                context.fill(shield, with: .color(color))
                return
            }
            var tri = Path()
            tri.move(to: CGPoint(x: s * 0.5, y: s * 0.10)); tri.addLine(to: CGPoint(x: s * 0.92, y: s * 0.86))
            tri.addLine(to: CGPoint(x: s * 0.08, y: s * 0.86)); tri.closeSubpath()
            context.stroke(tri, with: .color(color), style: StrokeStyle(lineWidth: width, lineJoin: .round))
            var bar = Path()
            bar.move(to: CGPoint(x: s * 0.5, y: s * 0.36)); bar.addLine(to: CGPoint(x: s * 0.5, y: s * 0.62))
            context.stroke(bar, with: .color(color), style: StrokeStyle(lineWidth: width, lineCap: .round))
            let r = width * 0.7
            context.fill(Path(ellipseIn: CGRect(x: s * 0.5 - r, y: s * 0.74 - r, width: 2 * r, height: 2 * r)), with: .color(color))
        }
    }
}

private enum PhysicalLength {
    /// UIKit exposes logical screen density, not the panel PPI. Apple phone points are based on 163 pt/in,
    /// full-size iPad points on 132 pt/in; converting through that density keeps the requested physical size.
    static func points(millimeters: Double) -> CGFloat {
        let pointsPerInch: CGFloat = UIDevice.current.userInterfaceIdiom == .pad ? 132 : 163
        return CGFloat(millimeters) * pointsPerInch / 25.4
    }
}
