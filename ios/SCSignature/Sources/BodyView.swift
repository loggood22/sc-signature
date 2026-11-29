import SwiftUI

/// "On foot" / "EVA" / downed / dead: the body, large.
struct BodyView: View {
    @Environment(\.theme) private var t
    let telemetry: Telemetry?

    var body: some View {
        let ctx = telemetry?.context ?? "unknown"
        let a = telemetry?.frames?.actor
        VStack(alignment: .leading, spacing: t.spacing) {
            if ctx == "dead" || ctx == "downed" {
                stateCard(ctx)
            }
            HStack(alignment: .firstTextBaseline, spacing: 14) {
                Text(title(ctx)).font(t.font(34, heading: true)).foregroundStyle(t.text)
                if let seat = a?.state?.seatDisplay { Text(t.label(seat)).font(t.font(14)).foregroundStyle(t.dim) }
                Spacer()
            }
            let v = a?.vitals
            let env = a?.environment
            Grid(alignment: .leading, horizontalSpacing: t.spacing, verticalSpacing: t.spacing) {
                GridRow {
                    big(L("Health"), Fmt.gauge(v?.health), v?.health?.fraction, low: 0.3)
                    big(L("Oxygen"), Fmt.gauge(v?.oxygen), v?.oxygen?.fraction, low: 0.25)
                }
                GridRow {
                    Panel(title: L("Air")) {
                        Text(env?.breathableAtmosphere.map { $0 ? L("Breathable") : L("NOT breathable") } ?? "—")
                            .font(t.font(40, heading: true))
                            .foregroundStyle(env?.breathableAtmosphere == false ? t.caution : t.text)
                        if env?.breathableAtmosphere == false {
                            Label(L("Helmet on"), systemImage: "exclamationmark.triangle").font(t.font(16)).foregroundStyle(t.caution)
                        }
                    }
                    Panel(title: L("Environment")) {
                        HStack(spacing: t.spacing * 2) {
                            Readout(label: L("Outside"), value: Fmt.num(env?.externalTemperature, 1), unit: "°C", size: 34)
                            Readout(label: L("Radiation"), value: Fmt.num(env?.ambientRadiationRate, 3), size: 34)
                            Readout(label: L("Gravity"), value: Fmt.num(v?.gravity, 2), unit: "g", size: 34)
                            Readout(label: L("Pressure"), value: Fmt.num(v?.pressure, 2), unit: "atm", size: 34)
                        }
                    }
                }
            }
            Panel(title: L("Body")) {
                HStack(alignment: .top, spacing: t.spacing * 1.5) {
                    Readout(label: L("Pulse"), value: Fmt.num(v?.heartRate), unit: "bpm", size: 34)
                    Readout(label: L("Body temp."), value: Fmt.num(v?.bodyTemperature?.current, 1), unit: "°C", size: 34)
                    Readout(label: L("Intoxication"), value: v?.intoxicationLevel.map(String.init) ?? "—", size: 34)
                    Readout(label: L("Balance"), value: a?.state?.uecBalance.map { QFmt.thousands(Double($0)) } ?? "—", unit: "aUEC", size: 34)
                }
                HStack(spacing: t.spacing * 1.5) {
                    GaugeBar(label: L("Hunger"), fraction: v?.hunger?.fraction, valueText: Fmt.gauge(v?.hunger), lowAt: 0.15)
                    GaugeBar(label: L("Thirst"), fraction: v?.thirst?.fraction, valueText: Fmt.gauge(v?.thirst), lowAt: 0.15)
                }
            }
            if let ev = telemetry?.events, !ev.isEmpty { EventsPanel(events: ev) }
        }
    }

    private func title(_ ctx: String) -> String {
        switch ctx {
        case "eva": return L("EVA — open space")
        case "on_foot": return L("On foot")
        case "dead": return L("Dead")
        case "downed": return L("Downed")
        default: return L("Pilot")
        }
    }

    private func big(_ label: String, _ value: String, _ fraction: Double?, low: Double) -> some View {
        Panel(title: label) {
            Text(value).font(t.font(64, heading: true)).monospacedDigit().foregroundStyle(t.text)
            GaugeBar(label: "", fraction: fraction, valueText: "", lowAt: low)
        }
    }

    private func stateCard(_ ctx: String) -> some View {
        HStack(spacing: 16) {
            Image(systemName: ctx == "dead" ? "xmark.octagon.fill" : "cross.case.fill").font(.system(size: 44, weight: .bold))
            VStack(alignment: .leading, spacing: 4) {
                Text(ctx == "dead" ? L("YOU DIED") : L("DOWNED — waiting for help")).font(t.font(36, heading: true))
                Text(ctx == "dead" ? L("The screen returns to normal after you respawn.")
                                   : L("Health is critical. A medic or a med-pen can revive you."))
                    .font(t.font(16))
            }
            Spacer()
        }
        .foregroundStyle(t.bg)
        .padding(t.spacing * 1.5)
        .background(ThemedFrame(corner: t.corner).fill(t.alert))
        .overlay(ThemedFrame(corner: t.corner).stroke(t.text, lineWidth: 3))
    }
}

struct EventsPanel: View {
    @Environment(\.theme) private var t
    let events: [GameEventItem]

    var body: some View {
        Panel(title: L("Events")) {
            ForEach(Array(events.suffix(5).reversed().enumerated()), id: \.offset) { _, e in
                KV(key: Fmt.words(e.type.replacingOccurrences(of: "ACTOR_", with: "")),
                   value: e.ago.map { L("%ld s ago", Int($0)) } ?? "")
            }
        }
    }
}
