import SwiftUI

/// "Scanner": what the last signature is, and the recent ones.
struct ScannerView: View {
    @Environment(\.theme) private var t
    let link: Link
    let scan: ScanPayload?
    let history: [ScanPayload]
    let telemetry: Telemetry?
    let onMiningReference: (String) -> Void
    @Environment(\.horizontalSizeClass) private var sizeClass

    var body: some View {
        let layout = sizeClass == .compact ? AnyLayout(VStackLayout(alignment: .leading, spacing: t.spacing))
                                           : AnyLayout(HStackLayout(alignment: .top, spacing: t.spacing * 1.5))
        layout {
            Panel(title: L("Scanner")) {
                current
                ActionGrid(link: link, ids: ["v_dec_scan_focus_level", "v_inc_scan_focus_level", "v_scanning_trigger_scan"])
                Spacer(minLength: 0)
                if let v = telemetry?.vehicle { shipStrip(v) }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            Panel(title: L("Last scans")) {
                if history.isEmpty {
                    Text("—").font(t.font(15)).foregroundStyle(t.dim)
                }
                ForEach(Array(history.prefix(10).enumerated()), id: \.offset) { i, h in
                    HStack(alignment: .firstTextBaseline) {
                        if h.status == "near" { Text("≈").foregroundStyle(t.dim) }
                        Text(h.headline).font(t.font(i == 0 ? 20 : 17, i == 0 ? .semibold : .regular))
                            .foregroundStyle(h.status == "unknown" ? t.dim : t.text).lineLimit(1)
                        Spacer(minLength: 8)
                        Text(QFmt.thousands(Double(h.value))).font(t.font(14)).monospacedDigit().foregroundStyle(t.dim)
                        Text(Fmt.clock(h.date, seconds: true))
                            .font(t.font(13)).monospacedDigit().foregroundStyle(t.dim)
                    }
                    .padding(.vertical, 4)
                    if i < min(history.count, 10) - 1 { Rectangle().fill(t.line).frame(height: max(0.5, t.lineWidth * 0.5)) }
                }
            }
            .frame(maxWidth: sizeClass == .compact ? .infinity : 400)
        }
    }

    @ViewBuilder private var current: some View {
        if let s = scan {
            VStack(alignment: .center, spacing: 10) {
                HStack(spacing: 5) {
                    Image(systemName: "mappin").font(.system(size: 14, weight: .semibold))
                    Text(t.label(L("Signature"))).font(t.font(12, .semibold)).tracking(2.6)
                }.foregroundStyle(t.dim)
                Text(Fmt.num(Double(s.value))).font(t.font(sizeClass == .compact ? 64 : 96, .bold, heading: true)).monospacedDigit()
                if let top = s.candidates.first {
                    Text(((s.status == "near" ? "≈ " : "") + "\(top.name) ×\(top.count)").uppercased())
                        .font(t.font(sizeClass == .compact ? 30 : 52, .bold, heading: true)).tracking(1.5).multilineTextAlignment(.center)
                    Text(top.detail ?? "").font(t.font(16)).monospacedDigit().foregroundStyle(t.dim).multilineTextAlignment(.center)
                    Button(L("Ore reference ›")) { onMiningReference(top.name) }
                        .font(t.font(14, .bold)).foregroundStyle(t.accent).buttonStyle(.plain)
                    if let chips = s.chips, chips.count > 1 {
                        Text(chips.map { "\($0.label ?? $0.icon.uppercased()) \($0.value.map { QFmt.thousands(Double($0)) } ?? "?")" }
                            .joined(separator: "  ·  "))
                            .font(t.font(16)).monospacedDigit().foregroundStyle(t.dim)
                    }
                    if s.readHow == "repaired" {
                        Label(L("One digit corrected to fit the table — check the number on screen"), systemImage: "exclamationmark.triangle")
                            .font(t.font(17)).foregroundStyle(t.caution)
                    }
                    if s.status == "near" {
                        Label(L("Not an exact multiple — check the number on screen"), systemImage: "exclamationmark.triangle")
                            .font(t.font(17)).foregroundStyle(t.caution)
                    }
                    if let note = top.note, !note.isEmpty {
                        Text(note).font(t.font(16)).foregroundStyle(t.dim).lineLimit(3)
                    }
                    if s.candidates.count > 1 {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(t.label(L("Same number also fits"))).font(t.font(13, .semibold)).tracking(t.tracking).foregroundStyle(t.dim)
                            ForEach(Array(s.candidates.dropFirst().prefix(4).enumerated()), id: \.offset) { _, c in
                                HStack(spacing: 10) {
                                    Text("\(c.name) ×\(c.count)").font(t.font(26, .semibold)).foregroundStyle(t.text)
                                    Text(c.categoryLabel ?? c.category).font(t.font(15)).foregroundStyle(t.dim)
                                }
                            }
                            if let more = s.more, more > 0 {
                                Text(L("+%ld more", more)).font(t.font(15)).foregroundStyle(t.dim)
                            }
                        }
                        .padding(.top, 8)
                    }
                } else {
                    Text(L("unknown signature")).font(t.font(64, heading: true)).foregroundStyle(t.text)
                    Text(QFmt.thousands(Double(s.value))).font(t.font(64, heading: true)).monospacedDigit().foregroundStyle(t.accent)
                    Text(L("Not in the table for the current mode on the PC.")).font(t.font(18)).foregroundStyle(t.dim)
                }
            }.frame(maxWidth: .infinity)
        } else {
            VStack(alignment: .leading, spacing: 10) {
                Text(L("Waiting for scan — ping a rock")).font(t.font(56, heading: true)).foregroundStyle(t.text)
                    .lineLimit(2).minimumScaleFactor(0.5)
                Text(L("The number on the scan chip above your crosshair (the one with the pin icon) appears here."))
                    .font(t.font(18)).foregroundStyle(t.dim)
            }
        }
    }

    private func shipStrip(_ v: VehicleState) -> some View {
        let ins = v.flight?.instruments
        return HStack(spacing: t.spacing * 2) {
            Readout(label: v.displayName ?? v.name ?? L("Ship"), value: Fmt.num(ins?.speed), unit: "m/s", size: 26)
            Readout(label: L("Hydrogen"), value: Fmt.fuel(ins?.hydrogenFuel), size: 26)
            Readout(label: L("Quantum"), value: Fmt.fuel(ins?.quantumFuel), size: 26)
            Readout(label: L("Radar alt"), value: ins?.inSpace == true ? L("space") : Fmt.num(ins?.radarAltitude),
                    unit: ins?.inSpace == true ? "" : "m", size: 26)
        }
        .padding(t.spacing)
        .overlay(ThemedFrame(corner: t.corner).stroke(t.line, lineWidth: t.lineWidth))
    }
}
