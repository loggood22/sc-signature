import SwiftUI

/// BODY in the V3 style (owner, 22.11: "HP is the main thing, in the middle; the rest in circles"):
/// a large health ring in the centre, smaller rings around it (oxygen, water, food, body temperature,
/// pulse), the environment below, aUEC small. In EVA oxygen moves up next to health.
/// A critical value is told by a word and a thicker double ring, never by colour alone.
struct BodyV3View: View {
    @Environment(\.theme) private var t
    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.pageHeight) private var pageHeight
    @Environment(\.pageWidth) private var pageWidth
    let telemetry: Telemetry?
    var link: Link? = nil
    var fillHeight: CGFloat? = nil

    var body: some View {
        let ctx = telemetry?.context ?? "unknown"
        let actor = telemetry?.frames?.actor
        VStack(alignment: .leading, spacing: 12) {
            if ctx == "dead" || ctx == "downed" { lifeLine(ctx) }
            if sizeClass == .regular {
                HStack(alignment: .top, spacing: 18) {
                    VStack(alignment: .leading, spacing: 12) {
                        status(actor, context: ctx)
                        environment(actor)
                    }
                    emotes(ctx).frame(width: min(410, pageWidth * 0.34))
                }
            } else {
                status(actor, context: ctx)
                environment(actor)
                emotes(ctx)
            }
        }
        .frame(minHeight: fillHeight ?? 0, alignment: .top)
    }

    private func status(_ actor: ActorFrame?, context: String) -> some View {
        let vitals = actor?.vitals
        let gauges = rings(vitals, eva: context == "eva")
        let compact = pageWidth < 560
        let diameter: CGFloat = compact ? 126 : 170
        let secondary: CGFloat = compact ? min(90, max(66, (pageWidth - 195) / 2)) : 110
        return Panel(title: title(context)) {
            HStack(alignment: .center, spacing: compact ? 4 : 10) {
                VStack(spacing: 4) {
                    ForEach(gauges.filter { $0.id == "oxygen" || $0.id == "water" }, id: \.id) { QRing(spec: $0, size: secondary) }
                }
                Spacer(minLength: 0)
                health(vitals, size: diameter)
                Spacer(minLength: 0)
                VStack(spacing: 4) {
                    ForEach(gauges.filter { $0.id == "food" || $0.id == "body" }, id: \.id) { QRing(spec: $0, size: secondary) }
                }
            }
            if let bpm = vitals?.heartRate, bpm > 0 { PulseTrace(bpm: bpm) }
            else { QRow(label: L("Pulse"), value: "—") }
            if let seat = actor?.state?.seatDisplay { Text(seat).font(t.font(13)).foregroundStyle(t.dim) }
        }
    }

    private func emotes(_ context: String) -> some View {
        let catalogue = link?.controls
        let buttons = catalogue?.groups.first(where: { $0.name == "Emotes" })?.buttons ?? []
        return Panel(title: L("Emotes")) {
            if buttons.isEmpty { Text(L("Waiting for the PC to send the key list…")).font(t.font(15)).foregroundStyle(t.dim) }
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 6) {
                ForEach(buttons) { button in
                    let enabled = catalogue?.allowed == true && button.bound && context == "on_foot"
                    Button { link?.send(action: button.action) } label: {
                        HStack(spacing: 8) {
                            Image(systemName: enabled ? "hand.tap" : "lock").font(.system(size: 13))
                            VStack(alignment: .leading, spacing: 2) {
                                Text(L(button.label)).font(t.font(15, .semibold))
                                Text(button.bound ? button.binding : L("no key bound")).font(t.font(12))
                            }
                        }
                        .padding(.horizontal, 8).frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .background(ThemedFrame(corner: t.corner).fill(t.bg))
                        .overlay(ThemedFrame(corner: t.corner).stroke(t.line, style: StrokeStyle(lineWidth: 1, dash: button.bound ? [] : [3, 3])))
                    }
                    .buttonStyle(.plain).disabled(!enabled).foregroundStyle(enabled ? t.text : t.dim)
                    .accessibilityIdentifier("body." + button.action)
                }
            }
            if context != "on_foot" { Label(L("On foot"), systemImage: "figure.walk").font(t.font(13)).foregroundStyle(t.dim) }
            if let result = link?.lastResult, buttons.contains(where: { $0.action == result.action }) {
                Label(result.ok ? L("Sent: %@", L(buttons.first { $0.action == result.action }?.label ?? result.action)) : result.reason,
                      systemImage: result.ok ? "checkmark.circle" : "xmark.octagon")
            }
        }
    }

    private func title(_ ctx: String) -> String {
        switch ctx {
        case "eva": return L("EVA")
        case "on_foot": return L("ON FOOT")
        case "dead": return L("DEAD")
        case "downed": return L("DOWNED")
        default: return L("PILOT")
        }
    }

    private func health(_ v: Vitals?, size: CGFloat) -> some View {
        let f = v?.health?.fraction
        let crit = (f ?? 1) < 0.3
        return QRing(spec: RingSpec(id: "health", label: L("Health"), fraction: f,
                                    value: v?.health?.current.map { Fmt.num($0) } ?? "—", unit: "",
                                    sub: v?.health.map { L("of %@", Fmt.num($0.max)) }, critical: crit, word: crit ? L("LOW") : nil),
                     size: size, main: true)
    }

    /// Smaller rings: order = left column (2), then right column.
    private func rings(_ v: Vitals?, eva: Bool) -> [RingSpec] {
        func pct(_ g: Gauge?) -> String { g?.fraction.map { "\(Int(($0 * 100).rounded()))" } ?? "—" }
        let water = v?.thirst?.fraction, food = v?.hunger?.fraction, ox = v?.oxygen?.fraction
        let temp = v?.bodyTemperature?.current
        // body temperature: the ring runs over 33–41 °C; outside 35–38.5 is told as LOW / HIGH
        let tempF = temp.map { max(0, min(1, ($0 - 33) / 8)) }
        let tempWord: String? = temp.flatMap { $0 < 35 ? L("LOW") : $0 > 38.5 ? L("HIGH") : nil }
        let pulse = v?.heartRate
        let pulseF = pulse.map { max(0, min(1, ($0 - 40) / 140)) }
        let pulseWord: String? = pulse.flatMap { $0 > 150 ? L("HIGH") : ($0 < 45 && $0 > 0) ? L("LOW") : nil }
        return [
            RingSpec(id: "water", label: L("Water"), fraction: water, value: pct(v?.thirst), unit: "%", sub: nil,
                     critical: (water ?? 1) < 0.2, word: (water ?? 1) < 0.2 ? L("LOW") : nil),
            RingSpec(id: "food", label: L("Food"), fraction: food, value: pct(v?.hunger), unit: "%", sub: nil,
                     critical: (food ?? 1) < 0.2, word: (food ?? 1) < 0.2 ? L("LOW") : nil),
            RingSpec(id: "oxygen", label: L("Oxygen"), fraction: ox, value: pct(v?.oxygen), unit: "%", sub: nil,
                     critical: (ox ?? 1) < 0.25, word: (ox ?? 1) < 0.25 ? L("LOW") : nil),
            RingSpec(id: "body", label: L("Body"), fraction: tempF, value: temp.map { Fmt.num($0, 1) } ?? "—", unit: "°C", sub: nil,
                     critical: tempWord != nil, word: tempWord),
            RingSpec(id: "pulse", label: L("Pulse"), fraction: pulseF, value: pulse.map { Fmt.num($0) } ?? "—", unit: "bpm", sub: nil,
                     critical: pulseWord != nil, word: pulseWord),
        ]
    }

    private func environment(_ a: ActorFrame?) -> some View {
        let env = a?.environment
        let v = a?.vitals
        let air = env?.breathableAtmosphere
        return Panel(title: L("Environment")) {
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 8) {
                reading("thermometer.medium", L("Outside"), Fmt.num(env?.externalTemperature, 1), "°C")
                reading("atom", L("Radiation"), Fmt.num(env?.ambientRadiationRate, 3), "R/s")
                reading("barometer", L("Pressure"), Fmt.num(v?.pressure, 2), "atm")
                reading("arrow.down.to.line", L("Gravity"), Fmt.num(v?.gravity, 2), "g")
            }
            Divider()
            HStack(spacing: 8) {
                Image(systemName: air == false ? "exclamationmark.triangle.fill" : "wind")
                Text(L("AIR")).font(t.font(13))
                Text(air.map { $0 ? L("BREATHABLE") : L("NOT BREATHABLE") } ?? "—").font(t.font(16, .bold))
                Spacer(minLength: 0)
            }.foregroundStyle(air == false ? t.caution : t.text)
            QRow(label: L("Balance"), value: (a?.state?.uecBalance.map { QFmt.thousands(Double($0)) } ?? "—") + " aUEC", size: 14)
        }
    }

    private func reading(_ icon: String, _ name: String, _ value: String, _ unit: String) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Label(name, systemImage: icon).font(t.font(13)).foregroundStyle(t.dim)
            Text(value + (value == "—" ? "" : " " + unit)).font(t.font(21, .bold)).monospacedDigit().foregroundStyle(t.text)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private func lifeLine(_ ctx: String) -> some View {
        HStack(spacing: 14) {
            Image(systemName: ctx == "dead" ? "xmark.octagon.fill" : "cross.case.fill").font(.system(size: 22, weight: .bold))
            Text(ctx == "dead" ? L("YOU DIED") : L("DOWNED — WAITING FOR HELP")).tracking(3)
            Spacer()
        }
        .font(t.font(Q.m, .bold))
        .foregroundStyle(t.bg)
        .padding(.horizontal, 18).padding(.vertical, 8)
        .background(Rectangle().fill(t.alert))
        .overlay(Rectangle().stroke(t.text, lineWidth: 2))
    }
}

struct RingSpec {
    /// stable id (the label is in the interface language)
    let id: String
    let label: String
    let fraction: Double?
    let value: String
    let unit: String
    let sub: String?
    let critical: Bool
    let word: String?
}

/// A ring gauge: 270° arc, segmented on verified cockpit themes (Gatac), smooth on the others.
/// Critical = a thicker outer ring plus an inner ring and a word; the colour only follows.
struct QRing: View {
    @Environment(\.theme) private var t
    let spec: RingSpec
    let size: CGFloat
    var main = false

    var body: some View {
        let lw: CGFloat = main ? size * 0.06 : size * 0.075
        ZStack {
            Canvas { ctx, sz in
                let c = CGPoint(x: sz.width / 2, y: sz.height / 2)
                let r = min(sz.width, sz.height) / 2 - lw
                let start = 135.0, sweep = 270.0
                let f = spec.fraction ?? 0
                if t.verified {
                    let n = main ? 36 : 24
                    for i in 0 ..< n {
                        let a0 = (start + sweep * Double(i) / Double(n)) * .pi / 180
                        let a1 = (start + sweep * (Double(i) + 0.72) / Double(n)) * .pi / 180
                        var p = Path()
                        p.addArc(center: c, radius: r, startAngle: .radians(a0), endAngle: .radians(a1), clockwise: false)
                        let lit = spec.fraction != nil && Double(i) < f * Double(n)
                        ctx.stroke(p, with: .color(lit ? (spec.critical ? t.caution : t.accent) : t.line), lineWidth: lw)
                    }
                } else {
                    var bg = Path()
                    bg.addArc(center: c, radius: r, startAngle: .degrees(start), endAngle: .degrees(start + sweep), clockwise: false)
                    ctx.stroke(bg, with: .color(t.line), style: StrokeStyle(lineWidth: lw, lineCap: .butt,
                                                                             dash: spec.fraction == nil ? [3, 4] : []))
                    if spec.fraction != nil {
                        var fg = Path()
                        fg.addArc(center: c, radius: r, startAngle: .degrees(start), endAngle: .degrees(start + sweep * f), clockwise: false)
                        ctx.stroke(fg, with: .color(spec.critical ? t.caution : t.accent), style: StrokeStyle(lineWidth: lw, lineCap: .butt))
                    }
                }
                if spec.critical {   // shape, not only colour: a second ring inside
                    var inner = Path()
                    inner.addArc(center: c, radius: r - lw * 1.4, startAngle: .degrees(start), endAngle: .degrees(start + sweep), clockwise: false)
                    ctx.stroke(inner, with: .color(t.caution), lineWidth: 2)
                }
            }
            VStack(spacing: main ? 4 : 2) {
                Text(spec.label.uppercased()).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
                HStack(alignment: .firstTextBaseline, spacing: 2) {
                    Text(spec.value).font(t.font(main ? 96 : Q.l, .bold)).monospacedDigit()
                        .foregroundStyle(spec.value == "—" ? t.dim : t.text).lineLimit(1).minimumScaleFactor(0.5)
                    if !spec.unit.isEmpty, spec.value != "—" { Text(spec.unit).font(t.font(Q.s)).foregroundStyle(t.dim) }
                }
                if let w = spec.word {
                    Text(w).font(t.font(Q.m, .bold)).tracking(2).foregroundStyle(t.caution)
                } else if let sub = spec.sub {
                    Text(sub).font(t.font(Q.s)).foregroundStyle(t.dim)
                }
            }
            .padding(lw * 2)
        }
        .frame(width: size, height: size)
        .overlay(alignment: .bottom) {
            if let icon = Self.icons[spec.id] {
                Image(systemName: icon).font(.system(size: max(10, size * 0.075), weight: .semibold))
                    .foregroundStyle(t.accent).padding(.bottom, size * 0.07).accessibilityHidden(true)
            }
        }
    }

    private static let icons = ["health": "heart.fill", "oxygen": "lungs.fill", "water": "drop.fill",
                                "food": "fork.knife", "body": "thermometer.medium", "pulse": "waveform.path.ecg",
                                "boost": "bolt.fill", "fuel": "fuelpump.fill"]
}

/// A beat marker animated at the received heart rate. It does not represent a measured ECG.
private struct PulseTrace: View {
    @Environment(\.theme) private var t
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let bpm: Double
    var body: some View {
        HStack {
            Label(L("Pulse"), systemImage: "heart").font(t.font(14, .semibold))
            TimelineView(.animation(minimumInterval: 1.0 / 24, paused: reduceMotion)) { context in
                Canvas { canvas, size in
                    let phase = reduceMotion ? 0.0 : (context.date.timeIntervalSinceReferenceDate * bpm / 60).truncatingRemainder(dividingBy: 1)
                    var path = Path()
                    for x in 0...Int(max(0, size.width)) {
                        let angle = (Double(x) / 56 - phase + 2).truncatingRemainder(dividingBy: 1)
                        let y = size.height * (0.72 - 0.54 * max(0, 1 - abs(angle - 0.5) * 7))
                        let point = CGPoint(x: CGFloat(x), y: y)
                        if x == 0 { path.move(to: point) } else { path.addLine(to: point) }
                    }
                    canvas.stroke(path, with: .color(t.accent), lineWidth: 2)
                }
            }.frame(height: 28).accessibilityHidden(true)
            Text(Fmt.num(bpm) + " bpm").monospacedDigit()
        }
    }
}
