import SwiftUI

/// "Ship" (and its vehicle / turret variants): every field of the telemetry stream.
/// Panels size to their content; the page scrolls if it has to, nothing is clipped.
struct ShipView: View {
    @Environment(\.theme) private var t
    @Environment(\.horizontalSizeClass) private var sizeClass
    let telemetry: Telemetry?
    var hologramStill: UIImage? = nil

    enum Variant { case ship, vehicle, turret }

    private var variant: Variant {
        switch telemetry?.context {
        case "vehicle": return .vehicle
        case "turret": return .turret
        default: return .ship
        }
    }

    /// Side by side on iPad, stacked on narrow screens (iPhone, folded Duo).
    private var columns: AnyLayout {
        sizeClass == .compact ? AnyLayout(VStackLayout(spacing: t.spacing))
                              : AnyLayout(HStackLayout(alignment: .top, spacing: t.spacing))
    }

    var body: some View {
        if let tel = telemetry, tel.frames?.vehicle != nil || tel.frames?.actor != nil {
            dashboard(tel)
        } else {
            empty
        }
    }

    private var empty: some View {
        VStack(alignment: .leading, spacing: 10) {
            ManufacturerMark(height: 60).padding(.bottom, 8)
            Text(L("No telemetry")).font(t.font(34, heading: true)).foregroundStyle(t.text)
            Text(telemetry?.status.map { L("PC says: %@", $0) + (telemetry?.source.map { " · \($0)" } ?? "") }
                 ?? L("Turn on “Telemetry” on the PC. In the game: USER.cfg line grpc.client.server.enabled = 1 (see README)."))
                .font(t.font(16)).foregroundStyle(t.dim)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private func dashboard(_ tel: Telemetry) -> some View {
        let v = tel.vehicle
        let stale = tel.isStale("vehicle")
        let pick = Fankit.shared.model(forShip: v?.name, className: v?.className, themeID: t.id)
        return VStack(alignment: .leading, spacing: t.spacing) {
            HStack(alignment: .firstTextBaseline, spacing: 14) {
                Text(v?.displayName ?? v?.name ?? L("On foot")).font(t.font(30, heading: true)).foregroundStyle(t.text).lineLimit(1)
                if let m = v?.manufacturerName ?? v?.manufacturer, !m.isEmpty {
                    Text(t.label(m)).font(t.font(14)).tracking(t.tracking).foregroundStyle(t.dim)
                }
                Text(t.label(variantName)).font(t.font(13, .semibold)).foregroundStyle(t.accent)
                Spacer()
                if stale, v != nil {
                    Label(L("vehicle data %@ s old", Fmt.num(tel.age?["vehicle"])), systemImage: "clock.badge.exclamationmark")
                        .font(t.font(13)).foregroundStyle(t.caution)
                }
            }
            switch variant {
            case .turret:
                columns {
                    VStack(spacing: t.spacing) { weaponsPanel(tel.frames?.weapons); countermeasures(tel.frames?.weapons) }
                        .frame(maxWidth: .infinity)
                    VStack(spacing: t.spacing) { annunciatorPanel(v); turretPanel(tel); weaponSettings(tel.frames?.weapons) }
                        .frame(maxWidth: .infinity)
                }
            case .vehicle, .ship:
                columns {
                    VStack(spacing: t.spacing) { flightPanel(v); gearPanel(v) }.frame(maxWidth: .infinity)
                    VStack(spacing: t.spacing) {
                        fuelPanel(v)
                        powerPanel(v)
                    }.frame(maxWidth: .infinity)
                    VStack(spacing: t.spacing) {
                        annunciatorPanel(v)
                        countermeasures(tel.frames?.weapons)
                        weaponsPanel(tel.frames?.weapons)
                    }.frame(maxWidth: .infinity)
                }
                if variant == .ship { assistPanel(v) }
            }
            columns {
                if pick != .none, variant != .turret {
                    Panel(title: L("Hologram")) { HologramView(pick: pick, still: hologramStill).frame(height: 230) }
                        .frame(maxWidth: sizeClass == .compact ? .infinity : 380)
                }
                actorPanel(tel.frames?.actor)
            }
            columns {
                if variant == .ship { weaponSettings(tel.frames?.weapons).frame(maxWidth: .infinity) }
                feedbackPanel(tel).frame(maxWidth: .infinity)
                if let ev = tel.events, !ev.isEmpty { EventsPanel(events: ev).frame(maxWidth: .infinity) }
            }
        }
        .opacity(stale && v != nil ? 0.75 : 1)
    }

    private var variantName: String {
        switch variant { case .ship: return L("Ship"); case .vehicle: return L("Vehicle"); case .turret: return L("Turret") }
    }

    // MARK: panels

    private func flightPanel(_ v: VehicleState?) -> some View {
        let ins = v?.flight?.instruments
        let space = ins?.inSpace == true
        return Panel(title: L("Flight")) {
            Grid(alignment: .leading, horizontalSpacing: 18, verticalSpacing: 12) {
                GridRow {
                    Readout(label: L("Speed"), value: Fmt.num(ins?.speed), unit: "m/s", size: 44)
                    Readout(label: L("Heading"), value: Fmt.num(ins?.heading), unit: "°", size: 44)
                }
                GridRow {
                    Readout(label: L("Altitude"), value: space ? L("space") : Fmt.num(ins?.altitude), unit: space ? "" : "m")
                    Readout(label: L("Radar alt"), value: space ? L("space") : Fmt.num(ins?.radarAltitude), unit: space ? "" : "m")
                }
                GridRow {
                    Readout(label: L("Vertical"), value: Fmt.num(ins?.verticalSpeedIndicator, 1), unit: "m/s")
                    Readout(label: "G", value: Fmt.num(ins?.gMeter?.current, 1),
                            unit: ins?.gMeter?.max.map { "/ " + Fmt.num($0, 1) } ?? "")
                }
                GridRow {
                    Readout(label: L("Atmosphere"), value: Fmt.num(ins?.atmosphericDensity, 4), size: 24)
                    Readout(label: L("Landed"), value: v?.flight?.state?.isLanded.map { $0 ? L("yes") : L("no") } ?? "—", size: 24)
                }
            }
        }
    }

    private func gearPanel(_ v: VehicleState?) -> some View {
        let fs = v?.flight?.state
        return Panel(title: L("Gear & doors")) {
            KV(key: L("Gear"), value: Fmt.words(fs?.gear))
            KV(key: "VTOL", value: Fmt.words(fs?.vtol))
            KV(key: L("Transformation"), value: Fmt.words(fs?.transformation))
            KV(key: L("Doors"), value: "\(Fmt.words(v?.doors?.openState)) · \(Fmt.words(v?.doors?.lockState))")
            KV(key: L("Lights"), value: v?.lightsEnabled.map { $0 ? L("On") : L("Off") } ?? "—")
        }
    }

    private func fuelPanel(_ v: VehicleState?) -> some View {
        let ins = v?.flight?.instruments
        let b = ins?.boost
        return Panel(title: L("Fuel & boost")) {
            GaugeBar(label: L("Hydrogen"), fraction: Fmt.fuelFraction(ins?.hydrogenFuel), valueText: Fmt.fuel(ins?.hydrogenFuel))
            // LIVE 4.10 does not send quantum fuel at all (the HUD shows it, the stream does not)
            GaugeBar(label: L("Quantum"), fraction: Fmt.fuelFraction(ins?.quantumFuel),
                     valueText: ins?.quantumFuel == nil ? L("not sent by game") : Fmt.fuel(ins?.quantumFuel))
            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .firstTextBaseline) {
                    Text(t.label(L("Boost"))).font(t.font(13, .semibold)).tracking(t.tracking).foregroundStyle(t.dim)
                    Spacer()
                    if b?.engaged == true { Text(t.label(L("engaged"))).font(t.font(13, .bold)).foregroundStyle(t.accent) }
                    if b?.critical == true {
                        Label(t.label(L("critical")), systemImage: "exclamationmark.octagon.fill").font(t.font(13, .bold)).foregroundStyle(t.alert)
                    }
                    Text(Fmt.fuel(b?.reserves)).font(t.font(30, heading: true)).monospacedDigit().foregroundStyle(t.text)
                }
                if t.segmented {
                    SegmentBar(fraction: b?.reserves.map { max(0, min(1, $0)) }, segments: 20, low: (b?.reserves ?? 1) < 0.15)
                        .frame(height: 20)
                } else {
                    GaugeBar(label: "", fraction: b?.reserves.map { max(0, min(1, $0)) }, valueText: "", lowAt: 0.15)
                }
                KV(key: L("Output"), value: Fmt.fuel(b?.output))
            }
        }
    }

    private func assistPanel(_ v: VehicleState?) -> some View {
        let s = v?.flight?.settings ?? [:]
        return Panel(title: L("Flight assist & HUD")) {
            ColumnsGrid(items: Self.ifcs, columns: sizeClass == .compact ? 2 : 4) { item in
                OnOff(label: item.1, on: telemetryField(s, item.0)?.isOn)
            }
        }
    }

    private func powerPanel(_ v: VehicleState?) -> some View {
        let p = v?.power ?? [:]
        return Panel(title: L("Power")) {
            ColumnsGrid(items: Self.power) { item in OnOff(label: item.1, on: telemetryField(p, item.0)) }
        }
    }

    @ViewBuilder private func annunciatorPanel(_ v: VehicleState?) -> some View {
        Panel(title: L("Annunciators")) {
            if t.slant > 0 {
                // cockpit layout: two staircase stacks of slanted tags (PWR…COOL left, QTM…MISL right)
                HStack(alignment: .top, spacing: 10) {
                    VStack(alignment: .trailing, spacing: 6) {
                        ForEach(Array(Self.annunciators.prefix(5).enumerated()), id: \.offset) { i, k in
                            AnnunciatorChip(name: k, state: v?.annunciators?[k]).padding(.leading, CGFloat(i) * t.slant)
                        }
                    }
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(Array(Self.annunciators.suffix(5).enumerated()), id: \.offset) { i, k in
                            AnnunciatorChip(name: k, state: v?.annunciators?[k]).padding(.trailing, CGFloat(4 - i) * t.slant)
                        }
                    }
                }
            } else {
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 8) {
                    ForEach(Self.annunciators, id: \.self) { k in AnnunciatorChip(name: k, state: v?.annunciators?[k]) }
                }
            }
        }
    }

    /// Countermeasures on one large line, so they are never pushed out of view by a long weapon list.
    private func countermeasures(_ w: WeaponsFrame?) -> some View {
        let cms = w?.countermeasures ?? []
        return Panel(title: L("Countermeasures")) {
            if cms.isEmpty {
                Text("—").font(t.font(18)).foregroundStyle(t.dim)
            } else {
                HStack(spacing: t.spacing * 2) {
                    ForEach(Array(cms.enumerated()), id: \.offset) { _, cm in
                        Readout(label: Fmt.words(cm.type), value: cm.amount.map(String.init) ?? "—", size: 40)
                    }
                }
            }
        }
    }

    private func weaponsPanel(_ w: WeaponsFrame?) -> some View {
        let list = w?.weapons ?? []
        let title = L("Weapons") + (w?.presetName.flatMap { $0.isEmpty ? nil : " · \($0)" } ?? "")
            + (w?.presetIndex.map { L(" · group %ld", $0 + 1) } ?? "")
        return Panel(title: title) {
            if list.isEmpty {
                Text("—").font(t.font(14)).foregroundStyle(t.dim)
            } else {
                // two columns once there are more than three, so 8 weapons still fit
                ColumnsGrid(items: list, columns: list.count > 3 ? 2 : 1) { wp in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(wp.display ?? wp.name ?? "—").font(t.font(14, .semibold)).foregroundStyle(t.text)
                            .lineLimit(2).fixedSize(horizontal: false, vertical: true)
                        Text(state(wp)).font(t.font(12)).foregroundStyle(wp.readyToFire == true ? t.accent : t.dim)
                    }
                }
            }
        }
    }

    private func state(_ wp: Weapon) -> String {
        var s = wp.isPowered == false ? L("unpowered") : (wp.readyToFire == true ? L("ready") : L("not ready"))
        if wp.containedInPreset == true { s += L(" · in group") }
        return s
    }

    private func weaponSettings(_ w: WeaponsFrame?) -> some View {
        let s = w?.settings ?? [:]
        return Panel(title: L("Weapon settings")) {
            ColumnsGrid(items: Self.weaponSettings) { item in OnOff(label: item.1, on: telemetryField(s, item.0)) }
        }
    }

    private func turretPanel(_ tel: Telemetry) -> some View {
        Panel(title: L("Turret")) {
            OnOff(label: L("Light amplification"), on: tel.frames?.turret?.lightAmplification)
            KV(key: L("Seat"), value: tel.frames?.actor?.state?.seatDisplay ?? "—")
        }
    }

    private func feedbackPanel(_ tel: Telemetry) -> some View {
        let f = tel.frames?.forceFeedback
        func ax(_ a: FeedbackAxes?) -> String {
            guard let a else { return "—" }
            return [("x", a.x), ("y", a.y), ("z", a.z)]
                .map { "\($0.0) \(Fmt.num($0.1?.resistance, 2))/\(Fmt.num($0.1?.damping, 2))" }
                .joined(separator: "  ")
        }
        return Panel(title: L("Force feedback")) {
            KV(key: L("Angular (res/damp)"), value: ax(f?.angular))
            KV(key: L("Linear (res/damp)"), value: ax(f?.linear))
            KV(key: L("Gunfire"), value: Fmt.num(f?.gunfire, 2))
            KV(key: L("Stick shaker"), value: Fmt.num(f?.stickShaker, 2))
        }
    }

    private func actorPanel(_ a: ActorFrame?) -> some View {
        let vit = a?.vitals
        let seat = a?.state?.seatDisplay ?? a?.state?.seatName
        return Panel(title: L("Pilot") + (seat.map { " · \($0)" } ?? "") + (a?.state?.crewRole.map { " · \(Fmt.words($0))" } ?? "")) {
            HStack(alignment: .top, spacing: t.spacing * 1.5) {
                VStack(spacing: 10) {
                    GaugeBar(label: L("Health"), fraction: vit?.health?.fraction, valueText: Fmt.gauge(vit?.health), lowAt: 0.3)
                    GaugeBar(label: L("Oxygen"), fraction: vit?.oxygen?.fraction, valueText: Fmt.gauge(vit?.oxygen), lowAt: 0.25)
                }
                VStack(spacing: 10) {
                    GaugeBar(label: L("Hunger"), fraction: vit?.hunger?.fraction, valueText: Fmt.gauge(vit?.hunger), lowAt: 0)
                    GaugeBar(label: L("Thirst"), fraction: vit?.thirst?.fraction, valueText: Fmt.gauge(vit?.thirst), lowAt: 0)
                }
            }
            HStack(alignment: .top, spacing: t.spacing) {
                Readout(label: L("Pulse"), value: Fmt.num(vit?.heartRate), unit: "bpm", size: 26)
                Readout(label: L("Body"), value: Fmt.num(vit?.bodyTemperature?.current, 1), unit: "°C", size: 26)
                Readout(label: L("Radiation"), value: Fmt.num(a?.environment?.ambientRadiationRate, 3), size: 26)
                Readout(label: L("Outside"), value: Fmt.num(a?.environment?.externalTemperature, 1), unit: "°C", size: 26)
            }
            .padding(.top, 6)
            HStack(alignment: .lastTextBaseline, spacing: t.spacing) {
                Readout(label: L("Balance"), value: a?.state?.uecBalance.map { QFmt.thousands(Double($0)) } ?? "—", unit: "aUEC", size: 26)
                Readout(label: L("Gravity / pressure"), value: "\(Fmt.num(vit?.gravity, 2)) g / \(Fmt.num(vit?.pressure, 2)) atm", size: 20)
                KV(key: L("Air"), value: a?.environment?.breathableAtmosphere.map { $0 ? L("Breathable") : L("Not breathable") } ?? "—")
            }
        }
    }

    static let annunciators = ["pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl"]
    /// computed: the labels follow the interface language
    static var power: [(String, String)] { [
        ("powerplants", L("Power plant")), ("engines", L("Engines")), ("weapons", L("Weapons")), ("coolers", L("Coolers")),
        ("lifeSupport", L("Life support")), ("gravityGenerators", L("Gravity")), ("sensors", L("Sensors")),
        ("shieldGenerators", L("Shield gen.")), ("shieldEmitters", L("Shield emit.")),
    ] }
    /// IFCS / HUD and weapon settings are the game's own option names: shown as in the game, not translated
    static let ifcs: [(String, String)] = [
        ("ifcsCoupled", "Coupled"), ("ifcsEsp", "ESP"), ("ifcsGSafe", "G-safe"), ("ifcsCruiseMode", "Cruise"),
        ("ifcsSpeedLimiter", "Spd limit"), ("ifcsProximityAssist", "Prox assist"),
        ("ifcsProximityAssistLanding", "Prox land"), ("ifcsStability", "Stability"), ("ifcsCore", "Core"),
        ("ifcsGravityCompensation", "Grav comp"), ("ifcsWindCompensation", "Wind comp"),
        ("ifcsCommandBehaviour", "Cmd behav"), ("ifcsSpacebreakEnablesBoost", "Brake+boost"),
        ("ifcsGSafeDisabledByBoost", "G-safe/boost"), ("advancedHudEnabledScm", "HUD adv SCM"),
        ("advancedHudEnabledNav", "HUD adv NAV"), ("advancedHudLabels", "HUD labels"),
        ("coursePrediction", "Course"), ("flightLightAmplification", "Light amp"),
    ]
    static let weaponSettings: [(String, String)] = [
        ("gimbalsLocked", "Gimbals"), ("staggeredFire", "Staggered"), ("precisionLines", "Prec lines"),
        ("magnifiedUi", "Magnified"), ("fallbackConvergenceDistance", "Fallbk conv"),
        ("useLagPips", "Lag pips"), ("useSinglePips", "Single pips"), ("useFadingPips", "Fading pips"),
    ]
}
