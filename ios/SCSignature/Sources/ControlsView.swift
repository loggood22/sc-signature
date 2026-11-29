import SwiftUI

/// "Controls": one tap = one key press in the game, sent through the PC.
/// The PC decides nothing: it presses the bound key once, only if the owner
/// allowed it there and the game window is in front.
struct ControlsView: View {
    @Environment(\.theme) private var t
    let link: Link
    let context: String

    var body: some View {
        VStack(alignment: .leading, spacing: t.spacing) {
            header
            if let cat = link.controls {
                let groups = cat.groups.filter { relevant($0.name) }
                if groups.isEmpty {
                    Text(L("Ship controls appear when you sit in a ship or a vehicle."))
                        .font(t.font(22)).foregroundStyle(t.dim)
                }
                ForEach(groups, id: \.name) { g in
                    Panel(title: groupLabel(g.name)) {
                        if g.name == "Emotes", !g.buttons.contains(where: \.bound) {
                            Text(L("Assign your favorite emotes in Star Citizen → Options → Keybindings → Advanced Controls. SC Signature will pick them up automatically."))
                                .font(t.font(14)).foregroundStyle(t.dim)
                        }
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: 190), spacing: 12)], spacing: 12) {
                            ForEach(g.buttons) { b in button(b, allowed: cat.allowed) }
                        }
                    }
                }
            } else {
                Text(L("Waiting for the PC to send the key list…")).font(t.font(20)).foregroundStyle(t.dim)
            }
        }
    }

    /// Only what fits the situation (on foot there is nothing to press in a ship).
    private func relevant(_ group: String) -> Bool {
        switch context {
        case "on_foot": return group == "Emotes"
        case "eva", "dead", "downed": return false
        case "turret": return group == "Combat"
        case "vehicle": return group == "Flight" || group == "Systems" || group == "Power"
        default: return group != "Emotes"
        }
    }

    private func groupLabel(_ group: String) -> String {
        group == "Power" ? L("Power distribution") : L(group)
    }

    @ViewBuilder private var header: some View {
        if let cat = link.controls, !cat.allowed {
            Label(L("Control is OFF on the PC — tray icon → “Allow control from iPad”"), systemImage: "lock.fill")
                .font(t.font(18, .semibold)).foregroundStyle(t.caution)
        } else {
            Label(L("One tap = one key press. Nothing is repeated or automated."), systemImage: "hand.tap")
                .font(t.font(16)).foregroundStyle(t.dim)
        }
        if let r = link.lastResult, !r.ok || r.action != "v_toggle_landing_system" {
            Label(r.ok ? L("Sent: %@", label(r.action)) : L("Refused: %@ — %@", label(r.action), r.reason),
                  systemImage: r.ok ? "checkmark.circle.fill" : "xmark.octagon.fill")
                .font(t.font(18, .semibold)).foregroundStyle(r.ok ? t.text : t.caution)
        }
    }

    private func label(_ action: String) -> String {
        link.controls?.groups.flatMap(\.buttons).first { $0.action == action }.map { L($0.label) } ?? action
    }

    @ViewBuilder func button(_ b: ControlButton, allowed: Bool) -> some View {
        let usable = allowed && b.bound
        let content = VStack(alignment: .leading, spacing: 4) {
                Text(t.label(L(b.label))).font(t.font(20, .bold, heading: true)).lineLimit(2).minimumScaleFactor(0.7)
                Text(b.bound ? b.binding + (b.source == "default" ? L(" · default binding") : "") : L("no key bound"))
                    .font(t.font(12)).foregroundStyle(t.dim).lineLimit(1)
                if let h = hint(b.hint) {
                    Text(L("now: %@", h)).font(t.font(13, .semibold)).foregroundStyle(t.accent)
                }
            }
            .frame(maxWidth: .infinity, minHeight: 84, alignment: .leading)
            .padding(.horizontal, 14 + (t.slant > 0 ? t.slant * 0.5 : 0)).padding(.vertical, 10)
            .foregroundStyle(usable ? t.text : t.dim)
            .background(shape.fill(usable ? t.panel : t.bg))
            .overlay(shape.stroke(usable ? t.accent.opacity(0.7) : t.line,
                                  style: StrokeStyle(lineWidth: usable ? 1.5 : 1, dash: b.bound ? [] : [5, 4])))
        if b.action == "v_power_toggle" || b.action.hasPrefix("v_power_toggle_") {
            PowerHold(enabled: usable, action: { link.send(action: b.action) }) { content }
        } else {
            Button { link.send(action: b.action) } label: { content }
                .buttonStyle(.plain).disabled(!usable)
        }
    }

    private var shape: AnyShape {
        t.slant > 0 ? AnyShape(Slanted(skew: t.slant)) : AnyShape(ThemedFrame(corner: t.corner))
    }

    /// Current state from telemetry, shown as a hint only (the button never decides by it).
    private func hint(_ key: String?) -> String? {
        guard let key, let tel = link.telemetry else { return nil }
        let v = tel.vehicle
        let s = v?.flight?.settings ?? [:]
        let p = v?.power ?? [:]
        func on(_ b: Bool?) -> String? { b.map { $0 ? L("on") : L("off") } }
        switch key {
        case "gear": return v?.flight?.state?.gear.map { Fmt.words($0) }
        case "vtol": return v?.flight?.state?.vtol.map { Fmt.words($0) }
        case "lights": return on(v?.lightsEnabled)
        case "esp": return s["ifcsEsp"].map { $0.isOn ? L("on") : L("off") }
        case "limiter": return s["ifcsSpeedLimiter"].map { $0.isOn ? L("on") : L("off") }
        case "coupled": return s["ifcsCoupled"].map { $0.isOn ? "coupled" : "decoupled" }
        case "power": return on(p["powerplants"])
        case "shields": return on(telemetryField(p, "shieldGenerators"))
        case "engines": return on(p["engines"])
        case "weapons_power": return on(p["weapons"])
        case "doors": return v?.doors?.openState.map { Fmt.words($0) }
        case "locks": return v?.doors?.lockState.map { Fmt.words($0) }
        case "decoy": return tel.frames?.weapons?.countermeasures?.first { $0.type == "DECOY" }?.amount.map { L("%ld left", $0) }
        case "noise": return tel.frames?.weapons?.countermeasures?.first { $0.type == "NOISE" }?.amount.map { L("%ld left", $0) }
        case "gimbal": return tel.frames?.weapons?.settings?["gimbalsLocked"].map { $0 ? L("locked") : L("gimballed") }
        default: return nil
        }
    }
}

/// Releasing early or moving off the control cancels the press. A completed hold sends once.
struct PowerHold<Content: View>: View {
    @Environment(\.theme) private var t
    @State private var began: Date?
    let enabled: Bool
    let action: () -> Void
    @ViewBuilder var content: Content

    var body: some View {
        content
            .foregroundStyle(enabled ? t.accent : t.dim)
            .overlay {
                if let began {
                    TimelineView(.animation) { context in
                        let progress = max(0, min(1, context.date.timeIntervalSince(began) / 0.5))
                        ZStack {
                            Circle().fill(t.bg)
                            Path { path in
                                let centre = CGPoint(x: 22, y: 22)
                                path.move(to: centre)
                                path.addArc(center: centre, radius: 21, startAngle: .degrees(-90),
                                            endAngle: .degrees(-90 + 360 * progress), clockwise: false)
                                path.closeSubpath()
                            }.fill(t.accent)
                            Circle().stroke(t.text, lineWidth: 1.5)
                        }.frame(width: 44, height: 44)
                    }.allowsHitTesting(false)
                }
            }
            .contentShape(Rectangle())
            .onLongPressGesture(minimumDuration: 0.5, maximumDistance: 18, perform: {
                if enabled { action() }
                began = nil
            }, onPressingChanged: { pressing in began = enabled && pressing ? Date() : nil })
            .disabled(!enabled)
            .onDisappear { began = nil }
            .accessibilityAddTraits(.isButton)
            .accessibilityHint(L("Hold for half a second"))
    }
}
