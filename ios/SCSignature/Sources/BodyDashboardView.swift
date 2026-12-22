import SwiftUI

/// Android parity body page.  Health remains the single central dial; pulse is
/// a number below it, never an invented ECG/waveform decoration.
struct BodyDashboardView: View {
    @Environment(\.theme) private var t
    @Environment(\.pageWidth) private var pageWidth
    @Environment(\.pageHeight) private var pageHeight
    let telemetry: Telemetry?
    let link: Link

    @AppStorage("showActivity") private var showActivity = true
    @State private var tracking = UserDefaults.standard.string(forKey: "liveShot") == "head"
    private var actor: ActorFrame? { telemetry?.frames?.actor }
    private var vitals: Vitals? { actor?.vitals }
    private var context: String { telemetry?.context ?? "unknown" }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            if context == "dead" || context == "downed" { emergency }
            // Compose splits this screen only on an actual tablet landscape.  An iPad
            // in portrait keeps the vertical reading order instead of squeezing the
            // emote grid into a side column.
            if pageWidth > pageHeight && pageWidth >= 680 {
                HStack(alignment: .top, spacing: 22) {
                    VStack(spacing: 16) { statusPanels }.frame(maxWidth: .infinity)
                    actions.frame(maxWidth: 360)
                }
            } else if scene == "head" {
                actions
                statusPanels
            } else { statusPanels; actions }
        }
    }

    private var scene: String? { link.frozenDemo ? UserDefaults.standard.string(forKey: "liveShot") : nil }

    @ViewBuilder private var statusPanels: some View {
        if scene == "activity" { activity }
        if scene != "mission" { status }
        MissionPanels(link: link)
        if scene == "mission" { status }
        if scene != "activity" { activity }
        environment
    }

    @ViewBuilder private var activity: some View {
        if showActivity, let items = telemetry?.frames?.activity, !items.isEmpty {
            Panel(title: L("Activity")) {
                ForEach(Array(items.prefix(20).enumerated()), id: \.offset) { _, item in
                    let kind = ["medical": "Medical bed", "hangar": "Hangar request completed",
                                "recovery": "Item recovery", "delivery": "Ship delivery"][item.kind ?? ""] ?? item.kind?.capitalized ?? ""
                    Text([item.time, L(kind), item.detail].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                        .font(t.font(13)).foregroundStyle(t.text)
                }
            }
        }
    }

    private var actions: some View {
        VStack(spacing: 12) {
            if link.controls?.groups.contains(where: { $0.name == "Player" && !$0.buttons.isEmpty }) == true {
                Panel(title: L("Player")) { ActionGrid(link: link, group: "Player") }
            }
            if link.controls?.groups.contains(where: { $0.name == "Head tracking & VR" && !$0.buttons.isEmpty }) == true {
                DisclosureGroup(L("Head tracking & VR"), isExpanded: $tracking) {
                    ActionGrid(link: link, group: "Head tracking & VR")
                }
            }
            emotes
        }
    }

    private var status: some View {
        let v = vitals
        return Panel(title: L("Player status")) {
            if let role = role { Text(role.uppercased()).font(t.font(12, .semibold)).tracking(1.4).foregroundStyle(t.dim) }
            GeometryReader { proxy in
                let dial = min(164, max(88, proxy.size.width * 0.33))
                HStack(alignment: .center, spacing: 14) {
                    VStack(spacing: 16) {
                        VitalLine(icon: .oxygen, label: L("Oxygen"), fraction: v?.oxygen?.fraction,
                                  value: percent(v?.oxygen), tint: Color(hex: 0x7BCFB2), lowAt: 0.25)
                        VitalLine(icon: .water, label: L("Water"), fraction: v?.thirst?.fraction,
                                  value: percent(v?.thirst), tint: Color(hex: 0x79C9EA), lowAt: 0.2)
                    }.frame(maxWidth: .infinity)
                    VStack(spacing: 5) {
                        HealthDial(fraction: v?.health?.fraction, value: Fmt.num(v?.health?.current), size: dial)
                        // Android PulseReadout: an ECG glyph with a dot running at the heart rate, the number, «bpm».
                        HStack(spacing: 4) {
                            PulseGlyph(bpm: v?.heartRate, ink: pulseLow ? t.caution : Color(hex: 0x59E1AD)).frame(width: 24, height: 24)
                            Text(Fmt.num(v?.heartRate)).font(t.font(22, .semibold)).monospacedDigit()
                            if v?.heartRate != nil { Text("bpm").font(t.font(11)).foregroundStyle(t.dim) }
                        }.accessibilityElement(children: .combine).accessibilityLabel(L("Pulse"))
                    }.frame(width: dial)
                    VStack(spacing: 16) {
                        VitalLine(icon: .temperature, label: L("Body temp"), fraction: temperatureFraction,
                                  value: Fmt.num(v?.bodyTemperature?.current, 1) + (v?.bodyTemperature?.current == nil ? "" : " °C"), tint: t.accent, critical: temperatureCritical)
                        VitalLine(icon: .food, label: L("Food"), fraction: v?.hunger?.fraction,
                                  value: percent(v?.hunger), tint: Color(hex: 0xE6BD72), lowAt: 0.2)
                    }.frame(maxWidth: .infinity)
                }.frame(width: proxy.size.width, height: max(dial + 32, 200))
            }
            .frame(height: 220)
        }
    }

    private var environment: some View {
        let env = actor?.environment
        let air = env?.breathableAtmosphere
        return Panel(title: L("Environment and body")) {
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible()), GridItem(.flexible()), GridItem(.flexible())], spacing: 8) {
                EnvironmentMetric(icon: .gravity, label: L("Gravity"), value: Fmt.num(vitals?.gravity, 2), unit: "g")
                EnvironmentMetric(icon: .pressure, label: L("Pressure"), value: Fmt.num(vitals?.pressure, 2), unit: "atm")
                EnvironmentMetric(icon: .temperature, label: L("Outside"), value: Fmt.num(env?.externalTemperature, 1), unit: "°C")
                EnvironmentMetric(icon: .radiation, label: L("Radiation"), value: Fmt.num(env?.ambientRadiationRate, 3), unit: "R/s")
            }
            HStack(spacing: 8) {
                BodyMetricGlyph(icon: .air, primary: air == false ? t.caution : t.text, secondary: t.text, warm: t.caution).frame(width: 18, height: 18)
                Text(L("AIR")).font(t.font(12)).foregroundStyle(t.dim)
                Text(air.map { $0 ? L("BREATHABLE") : L("NOT BREATHABLE") } ?? "—").font(t.font(13, .semibold))
            }.foregroundStyle(air == false ? t.caution : t.text)
            if air == false { Label(L("Helmet on"), systemImage: "exclamationmark.triangle.fill").font(t.font(13, .semibold)).foregroundStyle(t.caution) }
            if (vitals?.intoxicationLevel ?? 0) > 0 { Label(L("Intoxication") + " · \(vitals?.intoxicationLevel ?? 0)", systemImage: "exclamationmark.triangle.fill").font(t.font(13, .semibold)).foregroundStyle(t.caution) }
        }
    }

    private var emotes: some View {
        let catalogue = link.controls
        let buttons = catalogue?.groups.first(where: { $0.name == "Emotes" })?.buttons ?? []
        return Panel(title: L("Emotes")) {
            if buttons.isEmpty { Text(L("Waiting for the PC to send the key list…")).font(t.font(13)).foregroundStyle(t.dim) }
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 6) {
                ForEach(buttons) { button in
                    let enabled = catalogue?.allowed == true && button.bound
                    Button { link.send(action: button.action) } label: {
                        HStack(spacing: 7) {
                            Rectangle().fill(enabled ? t.accent : t.line).frame(width: 2, height: 18)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(L(button.label)).font(t.font(14)).lineLimit(1)
                                if button.bound && button.source != "game" { Text(button.binding).font(t.font(11)).foregroundStyle(t.dim) }
                            }
                            Spacer(minLength: 0)
                        }.padding(.horizontal, 8).frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
                            .background(t.panelRaised.opacity(enabled ? 1 : 0.48))
                    }.buttonStyle(.plain).disabled(!enabled).foregroundStyle(enabled ? t.text : t.dim)
                }
            }
            if buttons.contains(where: { !$0.bound }) { Text(L("Assign keys in the game to enable dimmed emotes")).font(t.font(12)).foregroundStyle(t.dim) }
        }
    }

    private var emergency: some View {
        HStack(spacing: 16) {
            Image(systemName: context == "dead" ? "xmark.octagon.fill" : "cross.case.fill").font(.system(size: 34, weight: .bold))
            VStack(alignment: .leading, spacing: 3) {
                Text(context == "dead" ? L("YOU DIED") : L("DOWNED — WAITING FOR HELP")).font(t.font(22, .bold))
                Text(context == "dead" ? L("You can respawn when the game allows it.") : L("Wait for help or a rescue.")).font(t.font(14))
            }
            Spacer()
        }.foregroundStyle(t.bg).padding(18).background(t.alert).overlay(Rectangle().stroke(t.text, lineWidth: 3))
    }

    private var role: String? {
        switch context { case "eva": return L("EVA"); case "on_foot": return L("ON FOOT"); case "dead": return L("DEAD"); case "downed": return L("DOWNED")
        case "seated": return actor?.state?.crewRole == "PILOT" ? L("Pilot") : nil; default: return nil }
    }
    private func percent(_ g: Gauge?) -> String { g?.fraction.map { "\(Int(($0 * 100).rounded()))%" } ?? "—" }
    private var temperatureFraction: Double? { vitals?.bodyTemperature?.current.map { max(0, min(1, ($0 - 33) / 8)) } }
    private var temperatureCritical: Bool { if let x = vitals?.bodyTemperature?.current { return x < 35 || x > 38.5 }; return false }
    private var pulseLow: Bool { if let x = vitals?.heartRate { return x > 150 || (x > 0 && x < 45) }; return false }
}

private struct HealthDial: View {
    @Environment(\.theme) private var t
    let fraction: Double?
    let value: String
    let size: CGFloat
    // Android HealthDial: 270° arc from 135° clockwise (gap at the bottom), 25 ticks outside the arc, inner disc.
    var body: some View {
        ZStack {
            Circle().fill(t.panel.opacity(0.6)).padding(size * 0.10)
            Circle().trim(from: 0, to: 0.75).stroke(t.line, style: StrokeStyle(lineWidth: size * 0.032, lineCap: .butt))
                .rotationEffect(.degrees(135)).padding(size * 0.055)
            if let fraction {
                Circle().trim(from: 0, to: 0.75 * min(max(fraction, 0), 1)).stroke(t.accent, style: StrokeStyle(lineWidth: size * 0.032, lineCap: .butt))
                    .rotationEffect(.degrees(135)).padding(size * 0.055)
            }
            ForEach(0 ... 24, id: \.self) { tick in
                Rectangle().fill(t.line)
                    .frame(width: 1, height: size * 0.02)
                    .offset(y: -size * 0.485)
                    .rotationEffect(.degrees(-135 + Double(tick) * 11.25))
            }
            VStack(spacing: 2) {
                BodyMetricGlyph(icon: .health, primary: fraction.map { $0 < 0.3 ? t.caution : t.accent } ?? t.accent, secondary: t.text, warm: t.caution).frame(width: size * 0.13, height: size * 0.13)
                Text(value).font(t.font(size * 0.27, .bold)).monospacedDigit().minimumScaleFactor(0.4)
                Text(L("Health")).font(t.font(11)).foregroundStyle(t.dim)
            }
        }.frame(width: size, height: size)
    }
}

/// Android `drawBodyMetricIcon(Pulse)`: a faint ECG trace and a bright dot with a fading trail running along it, one sweep per beat.
private struct PulseGlyph: View {
    let bpm: Double?
    let ink: Color
    private static let points: [(CGFloat, CGFloat)] = [(0, 0.55), (0.23, 0.55), (0.35, 0.30), (0.49, 0.82), (0.62, 0.44), (0.72, 0.55), (1, 0.55)]
    private static func y(_ x: CGFloat) -> CGFloat {
        for (a, b) in zip(points, points.dropFirst()) where x >= a.0 && x <= b.0 {
            return a.1 + (b.1 - a.1) * (x - a.0) / (b.0 - a.0)
        }
        return points.last!.1
    }
    var body: some View {
        TimelineView(.animation(paused: (bpm ?? 0) <= 0)) { ctx in
            Canvas { g, size in
                let w = size.width, h = size.height, sw = max(1.5, w * 0.08)
                guard let bpm, bpm > 0 else {
                    var line = Path(); line.move(to: CGPoint(x: 0, y: h / 2)); line.addLine(to: CGPoint(x: w, y: h / 2))
                    g.stroke(line, with: .color(.gray.opacity(0.5)), lineWidth: 1); return
                }
                let period = min(max(60.0 / bpm, 0.33), 1.5)
                let phase = CGFloat(ctx.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: period) / period)
                var trace = Path()
                trace.move(to: CGPoint(x: Self.points[0].0 * w, y: Self.points[0].1 * h))
                for p in Self.points.dropFirst() { trace.addLine(to: CGPoint(x: p.0 * w, y: p.1 * h)) }
                g.stroke(trace, with: .color(ink.opacity(0.18)), style: StrokeStyle(lineWidth: sw, lineCap: .round, lineJoin: .round))
                for i in stride(from: 14, through: 1, by: -1) {
                    let x = phase - CGFloat(i) * 0.018
                    guard x >= 0 else { continue }
                    let r = sw * (0.18 + CGFloat(15 - i) * 0.018)
                    g.fill(Path(ellipseIn: CGRect(x: x * w - r, y: Self.y(x) * h - r, width: 2 * r, height: 2 * r)), with: .color(ink.opacity(Double(15 - i) / 18)))
                }
                let c = CGPoint(x: phase * w, y: Self.y(phase) * h)
                g.fill(Path(ellipseIn: CGRect(x: c.x - sw * 1.45, y: c.y - sw * 1.45, width: sw * 2.9, height: sw * 2.9)), with: .color(ink.opacity(0.35)))
                g.fill(Path(ellipseIn: CGRect(x: c.x - sw * 0.72, y: c.y - sw * 0.72, width: sw * 1.44, height: sw * 1.44)), with: .color(.white.opacity(0.95)))
            }
        }
    }
}

private enum BodyMetricIcon { case health, oxygen, water, food, temperature, pulse, gravity, air, pressure, radiation }

/// Canvas port of Android OtherScreens.drawBodyMetricIcon.  These are deliberate
/// dashboard marks, not SF Symbols, and keep Android's primary/ink/warm layers.
private struct BodyMetricGlyph: View {
    let icon: BodyMetricIcon
    let primary: Color
    let secondary: Color
    let warm: Color

    var body: some View {
        Canvas { c, s in
            let w = s.width, h = s.height, sw = max(2, min(w, h) * 0.065)
            func line(_ points: [CGPoint], _ color: Color, _ width: CGFloat = sw) { var p = Path(); p.move(to: points[0]); for q in points.dropFirst() { p.addLine(to: q) }; c.stroke(p, with: .color(color), style: .init(lineWidth: width, lineCap: .round, lineJoin: .round)) }
            func circle(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat, _ color: Color, stroke: CGFloat? = nil) { let p = Path(ellipseIn: CGRect(x:x-r,y:y-r,width:2*r,height:2*r)); if let stroke { c.stroke(p, with: .color(color), lineWidth: stroke) } else { c.fill(p, with: .color(color)) } }
            switch icon {
            case .health:
                c.fill(Path(roundedRect: CGRect(x:w*0.35,y:h*0.05,width:w*0.30,height:h*0.90), cornerRadius:w*0.05), with: .color(primary.opacity(0.22)))
                c.fill(Path(roundedRect: CGRect(x:w*0.05,y:h*0.35,width:w*0.90,height:h*0.30), cornerRadius:w*0.05), with: .color(primary.opacity(0.22)))
                c.fill(Path(CGRect(x:w*0.40,y:h*0.12,width:w*0.20,height:h*0.76)), with: .color(secondary)); c.fill(Path(CGRect(x:w*0.12,y:h*0.40,width:w*0.76,height:h*0.20)), with: .color(secondary))
            case .oxygen, .air:
                func lung(_ flip: CGFloat) -> Path { var p = Path(); p.move(to:.init(x:w*0.5+flip*w*0.04,y:h*0.29)); p.addCurve(to:.init(x:w*0.5+flip*w*0.04,y:h*0.75), control1:.init(x:w*0.5+flip*w*0.15,y:h*0.25), control2:.init(x:w*0.5+flip*w*0.40,y:h*0.39)); p.addCurve(to:.init(x:w*0.5+flip*w*0.04,y:h*0.29), control1:.init(x:w*0.5+flip*w*0.37,y:h*0.91), control2:.init(x:w*0.5+flip*w*0.12,y:h*0.91)); p.closeSubpath(); return p }
                for p in [lung(-1), lung(1)] { c.fill(p, with:.color(primary.opacity(0.25))); c.stroke(p, with:.color(primary), style:.init(lineWidth:sw,lineCap:.round,lineJoin:.round)) }
                line([CGPoint(x:w*0.5,y:h*0.08),CGPoint(x:w*0.5,y:h*0.60)], secondary, sw*0.75); line([CGPoint(x:w*0.5,y:h*0.40),CGPoint(x:w*0.32,y:h*0.58)], warm, sw*0.55); line([CGPoint(x:w*0.5,y:h*0.40),CGPoint(x:w*0.68,y:h*0.58)], warm, sw*0.55)
            case .water:
                var p = Path(); p.move(to:.init(x:w*0.5,y:h*0.05)); p.addCurve(to:.init(x:w*0.18,y:h*0.66), control1:.init(x:w*0.42,y:h*0.25), control2:.init(x:w*0.18,y:h*0.48)); p.addCurve(to:.init(x:w*0.5,y:h*0.98), control1:.init(x:w*0.18,y:h*0.88), control2:.init(x:w*0.34,y:h*0.98)); p.addCurve(to:.init(x:w*0.82,y:h*0.66), control1:.init(x:w*0.66,y:h*0.98), control2:.init(x:w*0.82,y:h*0.88)); p.addCurve(to:.init(x:w*0.5,y:h*0.05), control1:.init(x:w*0.82,y:h*0.48), control2:.init(x:w*0.58,y:h*0.25)); p.closeSubpath(); c.fill(p,with:.color(primary.opacity(0.30))); c.stroke(p,with:.color(primary),style:.init(lineWidth:sw,lineCap:.round,lineJoin:.round)); var a = Path(); a.addArc(center:.init(x:w*0.5,y:h*0.61),radius:w*0.20,startAngle:.degrees(155),endAngle:.degrees(227),clockwise:false); c.stroke(a,with:.color(secondary.opacity(0.9)),lineWidth:sw*0.55)
            case .food:
                for x in [w*0.39,w*0.63] { circle(x,h*0.60,w*0.25,primary.opacity(0.30)); circle(x,h*0.60,w*0.25,primary,stroke:sw) }; line([CGPoint(x:w*0.50,y:h*0.38),CGPoint(x:w*0.58,y:h*0.10)],secondary); c.fill(Path(ellipseIn:.init(x:w*0.57,y:h*0.08,width:w*0.25,height:h*0.14)),with:.color(primary))
            case .temperature:
                line([CGPoint(x:w*0.5,y:h*0.12),CGPoint(x:w*0.5,y:h*0.72)],secondary,sw*1.7); line([CGPoint(x:w*0.5,y:h*0.38),CGPoint(x:w*0.5,y:h*0.72)],primary,sw*0.85); circle(w*0.5,h*0.77,w*0.20,secondary); circle(w*0.5,h*0.77,w*0.13,primary); line([CGPoint(x:w*0.68,y:h*0.26),CGPoint(x:w*0.84,y:h*0.26)],primary,sw*0.5); line([CGPoint(x:w*0.68,y:h*0.46),CGPoint(x:w*0.80,y:h*0.46)],primary,sw*0.5)
            case .pulse:
                let pts: [(CGFloat, CGFloat)] = [(0,0.55),(0.23,0.55),(0.35,0.30),(0.49,0.82),(0.62,0.44),(0.72,0.55),(1,0.55)]
                line(pts.map { .init(x:w*$0.0,y:h*$0.1) }, primary.opacity(0.65), sw)
            case .gravity:
                circle(w*0.5,h*0.18,w*0.11,secondary); line([CGPoint(x:w*0.5,y:h*0.31),CGPoint(x:w*0.5,y:h*0.66)],primary); line([CGPoint(x:w*0.5,y:h*0.40),CGPoint(x:w*0.27,y:h*0.53)],primary,sw*0.8); line([CGPoint(x:w*0.5,y:h*0.40),CGPoint(x:w*0.73,y:h*0.53)],primary,sw*0.8); line([CGPoint(x:w*0.5,y:h*0.64),CGPoint(x:w*0.34,y:h*0.88)],primary,sw*0.8); line([CGPoint(x:w*0.5,y:h*0.64),CGPoint(x:w*0.66,y:h*0.88)],primary,sw*0.8); line([CGPoint(x:w*0.12,y:h*0.94),CGPoint(x:w*0.88,y:h*0.94)],warm,sw*0.5)
            case .pressure:
                circle(w*0.5,h*0.5,w*0.27,primary.opacity(0.16)); circle(w*0.5,h*0.5,w*0.11,secondary,stroke:sw*0.7)
                for i in 0..<8 { let a = CGFloat(i) * .pi/4 - .pi/2; line([CGPoint(x:w*0.5+cos(a)*w*0.19,y:h*0.5+sin(a)*h*0.19),CGPoint(x:w*0.5+cos(a)*w*0.42,y:h*0.5+sin(a)*h*0.42)],primary,sw*0.65) }
            case .radiation:
                circle(w*0.5,h*0.5,w*0.09,secondary)
                for start in [-118.0,2.0,122.0] { var p = Path(); p.addArc(center:.init(x:w*0.5,y:h*0.5),radius:w*0.28,startAngle:.degrees(start),endAngle:.degrees(start+56),clockwise:false); c.stroke(p,with:.color(primary),lineWidth:w*0.13) }
                circle(w*0.5,h*0.5,w*0.44,warm.opacity(0.22),stroke:sw*0.45)
            }
        }
    }
}

private struct VitalLine: View {
    @Environment(\.theme) private var t
    let icon: BodyMetricIcon
    let label: String
    let fraction: Double?
    let value: String
    let tint: Color
    var lowAt: Double = -1
    var critical = false
    var body: some View {
        let warning = critical || ((fraction ?? 1) < lowAt)
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 5) { BodyMetricGlyph(icon: icon, primary: tint, secondary: t.text, warm: t.caution).frame(width: 16, height: 16); Text(label) }
                .font(t.font(12)).foregroundStyle(t.dim).lineLimit(1)
            Text(value).font(t.font(21, .semibold)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.6)
            GeometryReader { proxy in
                ZStack(alignment: .leading) { Rectangle().fill(t.line.opacity(0.5)); Rectangle().fill(warning ? t.caution : tint).frame(width: proxy.size.width * CGFloat(fraction ?? 0)) }
            }.frame(height: 2)
            if warning { Text(L("LOW")).font(t.font(10, .bold)).foregroundStyle(t.caution) }
        }
    }
}

private struct EnvironmentMetric: View {
    @Environment(\.theme) private var t
    let icon: BodyMetricIcon; let label: String; let value: String; let unit: String
    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 5) { BodyMetricGlyph(icon: icon, primary: t.accent, secondary: t.text, warm: t.caution).frame(width: 16, height: 16); Text(label) }
                .font(t.font(12)).foregroundStyle(t.dim).lineLimit(1)
            Text(value + (value == "—" ? "" : " " + unit)).font(t.font(17)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.6)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}

extension EnvironmentValues {
    @Entry var missionBlueprint: Binding<String?> = .constant(nil)
}

struct MissionPanels: View {
    @Environment(\.theme) private var t
    @Environment(\.missionBlueprint) private var openBlueprint
    let link: Link
    private var actor: ActorFrame? { link.telemetry?.frames?.actor }

    var body: some View {
        contract
        location
    }

    @ViewBuilder private var location: some View {
        let state = actor?.state
        let location = state?.location
        let names = location?.hierarchy?.compactMap(\.displayName).filter { !$0.isEmpty } ?? []
        let jurisdiction = location?.jurisdiction?.displayName ?? ""
        // armistice_zone is a plain bool: LIVE 5.0.205 sent false in New Babbage (19.12), so false is not proof of
        // "no armistice". Only an explicit exit in the log establishes that.
        if location?.logArmistice == true || location?.monitored != nil || location?.privateProperty != nil || !names.isEmpty || !jurisdiction.isEmpty || location?.armisticeZone == true || (state?.crimeStat ?? 0) > 0 {
            Panel(title: L("Location")) {
                if !names.isEmpty {
                    Text(names.suffix(3).joined(separator: " · ")).font(t.font(14, .semibold)).foregroundStyle(t.text)
                }
                if !jurisdiction.isEmpty { locationRow(L("Jurisdiction"), jurisdiction) }
                if let monitored = location?.monitored { locationRow(L("Monitored space"), monitored ? L("YES") : L("NO")) }
                if let property = location?.privateProperty { locationRow(L("Private property"), property ? L("YES") : L("NO")) }
                if let armistice = location?.armisticeZone, armistice || location?.logArmistice == true {
                    Label(armistice ? L("ARMISTICE ZONE") : L("NO ARMISTICE"), systemImage: armistice ? "shield" : "shield.slash")
                        .font(t.font(12, .semibold)).foregroundStyle(armistice ? t.text : t.dim)
                        .padding(.horizontal, 7).padding(.vertical, 5).background(t.panelRaised)
                }
                if let crime = state?.crimeStat, crime > 0 {
                    Label(L("CRIME STAT %ld", crime), systemImage: "exclamationmark.octagon")
                        .font(t.font(12, .bold)).foregroundStyle(t.caution)
                        .padding(.horizontal, 7).padding(.vertical, 5).background(t.caution.opacity(0.16))
                }
            }
        }
    }

    private var missions: [ContractDetails] {
        if let list = actor?.state?.missions { return list }
        guard let tracked = actor?.state?.trackedContract, var d = tracked.details else { return [] }
        d.revision = tracked.revision
        d.status = "tracked"
        return [d]
    }

    @ViewBuilder private var contract: some View {
        ForEach(missions.filter { $0.title != nil || $0.currentObjective?.text != nil || $0.giverName != nil },
                id: \.contractId) { d in
            Panel(title: L("Mission") + " · " + L((d.status ?? "tracked").capitalized)) {
                if let title = d.title { Text(title).font(t.font(15, .semibold)).foregroundStyle(t.text) }
                if let giver = d.giverName, !giver.isEmpty { locationRow(L("Giver"), giver) }
                if let text = d.currentObjective?.text, !text.isEmpty {
                    let key = "\(d.revision ?? 0)·\(text)·\(d.objectiveState ?? "")"
                    ZStack(alignment: .leading) {
                        Text(text).font(t.font(17, .semibold)).foregroundStyle(t.text)
                            .id(key).transition(.opacity.combined(with: .offset(y: 3)))
                    }.animation(.easeOut(duration: 0.22), value: key)
                }
                if let total = d.objectivesTotal, total > 0 {
                    let done = d.objectivesCompleted ?? 0
                    HStack {
                        ProgressView(value: Double(min(total, max(0, done))), total: Double(total)).tint(t.accent)
                        Text("\(done)/\(total)").font(t.font(13, .semibold)).monospacedDigit()
                    }
                }
                if let end = d.endsAtUnixMs, end > 0 { countdown(end) }
                if let result = d.result { Text(result).font(t.font(13)).foregroundStyle(t.text) }
                if let rep = d.reputation { locationRow(L("Rep"), rep) }
                let facts = [d.reward.map { (Double($0).map { QFmt.thousands($0) } ?? $0) + " aUEC" }, d.missionType, d.systems?.joined(separator: " · ")]
                    .compactMap { $0 }.filter { !$0.isEmpty }
                if !facts.isEmpty { Text(facts.joined(separator: " · ")).font(t.font(14)).foregroundStyle(t.text) }
                ForEach(d.blueprints ?? [], id: \.id) { bp in
                    if let id = bp.id {
                        Button { openBlueprint.wrappedValue = id } label: { Label(bp.name ?? id, systemImage: "doc.text") }
                            .accessibilityIdentifier("mission.blueprint." + id)
                            .font(t.font(14)).foregroundStyle(t.accent)
                    }
                }
            }
        }
    }

    private func countdown(_ end: Int64) -> some View {
        TimelineView(.periodic(from: .now, by: 1)) { tick in
            let now = link.frozenDemo ? (link.lastTelemetry ?? tick.date) : tick.date
            let game = link.telemetry?.gameDate(at: now, received: link.lastTelemetry) ?? now
            if Double(end) <= game.timeIntervalSince1970 * 1000 {
                Label(L("Overdue"), systemImage: "exclamationmark.triangle").foregroundStyle(t.caution)
            } else {
                locationRow(L("Time left"), timeLeft(end, game))
            }
        }
    }

    private func locationRow(_ label: String, _ value: String) -> some View {
        HStack(spacing: 8) {
            Text(label).font(t.font(12)).foregroundStyle(t.dim)
            Spacer(minLength: 8)
            Text(value).font(t.font(13, .semibold)).foregroundStyle(t.text).multilineTextAlignment(.trailing)
        }
    }
    private func timeLeft(_ endsAtUnixMs: Int64, _ now: Date) -> String {
        let seconds = max(0, Int(Double(endsAtUnixMs) / 1_000 - now.timeIntervalSince1970))
        return seconds >= 3_600 ? String(format: "%d:%02d:%02d", seconds / 3_600, (seconds % 3_600) / 60, seconds % 60) : String(format: "%d:%02d", seconds / 60, seconds % 60)
    }
}
