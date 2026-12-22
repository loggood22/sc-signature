import SwiftUI

/// Android parity dashboard: a short overview first, with the same selectable
/// systems, weapons and data pages as the Compose implementation.
struct ShipDashboardView: View {

    /// Android `deployment()`: RETRACTED → UP, DEPLOYED → DOWN.
    static func deployment(_ s: String?) -> String {
        switch s {
        case "RETRACTED": return L("UP")
        case "DEPLOYED": return L("DOWN")
        case "DEPLOYING": return L("Deploying")
        case "RETRACTING": return L("Retracting")
        default: return "—"
        }
    }
    @Environment(\.theme) private var t
    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.pageWidth) private var pageWidth
    let telemetry: Telemetry?
    let history: [ScanPayload]
    let link: Link
    @State private var more = false
    @State var page = "overview"

    private var vehicle: VehicleState? { telemetry?.vehicle }
    private var weapons: WeaponsFrame? { telemetry?.frames?.weapons }
    private var wide: Bool { sizeClass == .regular }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            AlertLine(annunciators: vehicle?.annunciators)
            dashboardTabs
            if vehicle != nil && telemetry?.isStale("vehicle") == true {
                Label(L("vehicle data %@ s old", Fmt.num(telemetry?.age?["vehicle"])), systemImage: "exclamationmark.triangle")
                    .font(t.font(14, .semibold)).foregroundStyle(t.caution)
            }
            if let role = operatorLabel {
                StatusRow(label: L("Operator mode"), value: role.uppercased())
            }
            switch page {
            case "systems": systems
            case "weapons": weaponsPage
            case "data": data
            default: overview
            }
        }
        .opacity(vehicle != nil && telemetry?.isStale("vehicle") == true ? 0.75 : 1)
    }

    private var operatorMode: String? { telemetry?.frames?.actor?.state?.operatorMode }
    private var operatorLabel: String? {
        switch operatorMode {
        case "MINING": return L("Mining")
        case "SALVAGE": return L("Salvage")
        case "REFUEL": return L("Refuel")
        case "TURRET": return L("Turret")
        case "MISSILE": return L("Missile")
        case "COMBAT": return L("Combat")
        case "QUANTUM_NAVIGATION": return L("Quantum mode")
        default: return nil
        }
    }

    private var dashboardTabs: some View {
        HStack(spacing: 4) {
            ForEach([(L("Overview"), "overview"), (L("Systems"), "systems"),
                     (L("Weapons"), "weapons"), (L("Data"), "data")], id: \.1) { item in
                Button { withAnimation(.easeInOut(duration: 0.18)) { page = item.1 } } label: {
                    Text(item.0.uppercased()).font(t.font(12, page == item.1 ? .bold : .medium))
                        .tracking(1.2).foregroundStyle(page == item.1 ? t.text : t.dim)
                        .padding(.horizontal, 11).padding(.vertical, 8)
                        .background(page == item.1 ? t.accent.opacity(0.12) : .clear,
                                    in: RoundedRectangle(cornerRadius: 6))
                        .overlay(alignment: .bottom) { Rectangle().fill(page == item.1 ? t.accent : .clear).frame(height: 2) }
                }
                .buttonStyle(.plain).accessibilityIdentifier("ship." + item.1)
            }
            Spacer(minLength: 0)
        }
        .overlay(alignment: .bottom) { Rectangle().fill(t.line).frame(height: t.lineWidth) }
    }

    private var overview: some View {
        VStack(spacing: 12) {
            if operatorMode == "MINING" || operatorMode == "SALVAGE" {
                ActionGrid(link: link, group: operatorMode == "MINING" ? "Mining" : "Salvage")
                lastScan
            }
            if operatorMode == "REFUEL" {
                Panel(title: L("Refuel")) {
                    FuelLine(label: L("H-fuel"), fraction: vehicle?.flight?.instruments?.hydrogenFuel)
                    FuelLine(label: L("Q-fuel"), fraction: vehicle?.flight?.instruments?.quantumFuel)
                }
            }
            if pageWidth >= 960 {
                // owner 01.12: the three columns are the same height (the tallest one sets it)
                HStack(alignment: .top, spacing: 12) {
                    powerConsole.frame(maxWidth: .infinity, maxHeight: .infinity)
                    flightReadout.frame(maxWidth: .infinity, maxHeight: .infinity)
                    VStack(spacing: 12) { countermeasures; configuration.frame(maxHeight: .infinity) }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                }.fixedSize(horizontal: false, vertical: true)
            } else {
                VStack(spacing: 12) {
                    flightReadout
                    if pageWidth >= 550 {
                        HStack(alignment: .top, spacing: 12) {
                            powerConsole.frame(maxWidth: .infinity, maxHeight: .infinity)
                            VStack(spacing: 12) { countermeasures; configuration.frame(maxHeight: .infinity) }
                                .frame(maxWidth: .infinity, maxHeight: .infinity)
                        }.fixedSize(horizontal: false, vertical: true)
                    } else {
                        powerConsole
                        countermeasures
                        configuration
                    }
                }
            }
            flightCommands
            if link.controls?.groups.contains(where: { $0.name == "Docking" && !$0.buttons.isEmpty }) == true {
                Panel(title: L("Docking")) { ActionGrid(link: link, group: "Docking") }
            }
            if link.control("v_transform_deploy") != nil || link.control("v_transform_retract") != nil {
                if telemetry?.frames?.transformKnown == true {
                    transforms
                } else {
                    DisclosureGroup(L("More"), isExpanded: $more) { transforms }
                        .onChange(of: vehicle?.className) { _, _ in more = false }
                }
            }
            modeCommands
        }
    }

    private var powerConsole: some View {
        let all = link.controls?.groups.flatMap(\.buttons) ?? []
        return Panel(title: L("Power")) {
            PowerKey(title: L("System power"), state: value(vehicle?.power, "powerplants"),
                     button: all.first { $0.action == "v_power_toggle" }, link: link, hold: true,
                     fullWidth: true, showsPowerSymbol: true)
            ForEach(powerChannels, id: \.key) { channel in
                let prefix = "v_engineering_assignment_\(channel.assignment)_"
                HStack(spacing: 6) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(channel.name).font(t.font(14, .semibold))
                        Text(onOff(value(vehicle?.power, channel.key))).font(t.font(11)).foregroundStyle(t.dim)
                    }.frame(maxWidth: .infinity, alignment: .leading)
                    PowerKey(title: "−", state: nil, button: all.first { $0.action == prefix + "decrease" }, link: link)
                    PowerKey(title: "+", state: nil, button: all.first { $0.action == prefix + "increase" }, link: link)
                    PowerKey(title: "⏻", state: value(vehicle?.power, channel.key), button: all.first { $0.action == channel.toggle }, link: link, hold: true)
                }
                .padding(.top, 4).overlay(alignment: .top) { Rectangle().fill(t.line.opacity(0.55)).frame(height: 1) }
            }
            PowerKey(title: L("Balance power"), state: nil,
                     button: all.first { $0.action == "v_engineering_assignment_reset" }, link: link,
                     fullWidth: true)
            if link.controls == nil { Text(L("Waiting for the PC to send the key list…")).font(t.font(12)).foregroundStyle(t.dim) }
        }
    }

    private var flightReadout: some View {
        let ins = vehicle?.flight?.instruments
        let boost = ins?.boost
        return Panel(title: L("Speed")) {
            HStack(alignment: .center, spacing: 14) {
                VStack(spacing: 4) {
                    HStack(alignment: .lastTextBaseline, spacing: 4) {
                        SmoothSpeed(speed: ins?.speed)
                        Text("m/s").font(t.font(13)).foregroundStyle(t.dim)
                    }
                    AndroidHeadingTape(heading: ins?.heading)
                    masterModeBadge
                }.frame(maxWidth: .infinity)
                VStack(spacing: 5) {
                    Text(L("BOOST")).font(t.font(11)).foregroundStyle(t.dim)
                    VerticalMeter(fraction: boost?.reserves, critical: boost?.critical == true).frame(width: 12, height: 70)
                    Text(Fmt.fuel(boost?.reserves)).font(t.font(12, .semibold)).monospacedDigit()
                }
            }
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(L("G-LOAD")).font(t.font(12)).foregroundStyle(t.dim)
                    Text(Fmt.num(ins?.gMeter?.current, 1) + " g").font(t.font(22, .semibold)).monospacedDigit()
                }
                Spacer()
                VStack(alignment: .trailing, spacing: 2) {
                    Text(L("Scale max. %@ g", Fmt.num(ins?.gMeter?.max, 1))).font(t.font(12)).foregroundStyle(t.dim)
                    Text("G-safe · " + settingWord(vehicle?.flight?.settings, "ifcsGSafe"))
                        .font(t.font(12, .semibold)).foregroundStyle(t.accent)
                }
            }
            ActionGrid(link: link, ids: ["v_ifcs_speed_limiter_down", "v_ifcs_speed_limiter_up", "v_ifcs_reset_gmeter_max"])
            shieldSectors
            if let level = vehicle?.shields?.level { FuelLine(label: L("Shields"), fraction: level) }
            if let health = vehicle?.health { FuelLine(label: L("Hull"), fraction: health) }
            quantumTravel
            if operatorMode != "REFUEL" {
                FuelLine(label: L("H-fuel"), fraction: ins?.hydrogenFuel)
                FuelLine(label: L("Q-fuel"), fraction: ins?.quantumFuel)
            }
        }
    }

    @ViewBuilder private var masterModeBadge: some View {
        if let master = vehicle?.masterMode, let mode = master.mode, mode != "UNSPECIFIED" {
            HStack(spacing: 5) {
                Image(systemName: master.mode?.uppercased() == "SCM" ? "triangle" : master.mode?.uppercased() == "NAVIGATION" || master.mode?.uppercased() == "NAV" ? "mappin" : "lock")
                    .font(.system(size: 12, weight: .semibold))
                Text(masterModeLabel(master.mode) + (master.spooled == true ? " · " + L("SPOOLED") : ""))
                    .font(t.font(12, .semibold)).tracking(1).lineLimit(1)
            }
            .foregroundStyle(t.text).padding(.horizontal, 6).padding(.vertical, 4)
            .background(t.panel).overlay(Rectangle().stroke(t.line, lineWidth: t.lineWidth))
        }
    }

    @ViewBuilder private var quantumTravel: some View {
        if let log = telemetry?.frames?.logQuantum {
            if vehicle?.quantumTravel?.destination?.displayName?.isEmpty != false, let name = log.target {
                StatusRow(label: L("Destination"), value: name)
                if log.fuelRequested == true { StatusRow(label: L("Fuel requested"), value: "✓") }
            }
            if let phase = log.phase { StatusRow(label: L("Quantum travel"), value: L(phase.capitalized)) }
        }
        if let q = vehicle?.quantumTravel, ["ALIGNING", "SPOOLING", "TRAVELING", "COOLDOWN", "IDLE"].contains(q.phase?.uppercased() ?? "") {
            StatusRow(label: L("Quantum travel"), value: quantumStateLabel(q.phase))
            FuelLine(label: L("Spool"), fraction: q.spoolRatio)
            FuelLine(label: L("Calibration"), fraction: q.calibrationRatio)
            if let name = q.destination?.displayName { StatusRow(label: L("Destination"), value: name) }
            if let eta = q.etaSeconds { StatusRow(label: L("ETA"), value: quantumETA(eta)) }
            if let distance = q.remainingDistanceM { StatusRow(label: L("Distance"), value: quantumDistance(distance)) }
            // Owner 19.12: the jump itself, one tap = one game action; shown only when the game offers it.
            if let jump = (link.controls?.groups.flatMap(\.buttons) ?? []).first(where: { $0.action == "v_toggle_qdrive_engagement" && $0.source == "game" }) {
                PowerKey(title: L("Quantum jump"), state: nil, button: jump, link: link, fullWidth: true)
            }
        }
    }

    // Only the four-face layout has cockpit labels. Preserve other arrays in wire order.
    private var shieldFaces: [(String, Double)] {
        let keys = ["fore", "starboard", "aft", "port"]
        let labels = [L("Fore"), L("Starboard"), L("Aft"), L("Port")]
        if let faces = vehicle?.shields?.faces, !faces.isEmpty {
            return faces.enumerated().map { i, value in (faces.count == 4 ? labels[i] : String(i + 1), value) }
        }
        return keys.enumerated().compactMap { i, key in vehicle?.shieldSectors?[key].map { (labels[i], $0) } }
    }

    @ViewBuilder private var shieldSectors: some View {
        let rows = shieldFaces
        if !rows.isEmpty {
            Text(L("Shield faces").uppercased()).font(t.font(11, .semibold)).tracking(1.3).foregroundStyle(t.dim)
            LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: min(rows.count, 4)), spacing: 6) {
                ForEach(rows.indices, id: \.self) { i in
                    let (label, value) = rows[i]
                    VStack(spacing: 3) {
                        Text(label).font(t.font(10)).foregroundStyle(t.dim).lineLimit(1)
                        SegmentBar(fraction: value, segments: 6, low: value < 0.55).frame(height: 5)
                        Text(Fmt.fuel(value)).font(t.font(11, .semibold)).monospacedDigit()
                    }.frame(maxWidth: .infinity)
                }
            }
        }
    }

    private var countermeasures: some View {
        Panel(title: L("Countermeasures")) {
            HStack(spacing: 10) {
                counter("DECOY", L("Decoy")); counter("NOISE", L("Noise"))
            }
        }
    }

    private func counter(_ type: String, _ label: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(t.font(13)).foregroundStyle(t.dim)
            Text(weapons?.countermeasures?.first { $0.type == type }?.amount.map(String.init) ?? "—")
                .font(t.font(30, .semibold)).monospacedDigit()
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private var configuration: some View {
        Panel(title: L("Configuration")) {
            if let night = link.control("v_light_amplification_toggle") {
                let word = settingWord(vehicle?.flight?.settings, "flightLightAmplification")
                ConfigurationTile(title: L("Night vision"), status: word, icon: "moon", active: word == L("ON"),
                                  button: night, link: link)
            }
            ConfigurationTile(title: L("Lights"), status: onOff(vehicle?.lightsEnabled), icon: "lightbulb",
                              active: vehicle?.lightsEnabled == true,
                              button: link.controls?.groups.flatMap(\.buttons).first { $0.action == "v_lights" }, link: link)
        }
    }

    @ViewBuilder private var modeCommands: some View {
        let buttons = link.controls?.groups.flatMap(\.buttons) ?? []
        let ids = ["v_set_flight_mode", "v_set_guns_mode", "v_set_scan_mode", "v_set_mining_mode",
                   "v_set_salvage_mode", "v_set_refuel_mode", "v_set_quantum_mode", "v_master_mode_set_nav", "v_master_mode_set_scm"]
        let modes = ids.compactMap { id in buttons.first { $0.action == id && $0.source == "game" } }
        if !modes.isEmpty {
            Panel(title: L("Operator mode")) {
                LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: wide ? 5 : 3), spacing: 6) {
                    ForEach(modes) { button in
                        PowerKey(title: L(button.label), state: nil, button: button, link: link, fullWidth: true)
                    }
                }
            }
        }
    }

    private var transforms: some View {
        ActionGrid(link: link, ids: ["v_transform_deploy", "v_transform_retract"])
    }

    private var flightCommands: some View {
        let buttons = link.controls?.groups.flatMap(\.buttons) ?? []
        return HStack(spacing: 8) {
            CommandKey(title: L("Flight ready"), icon: "checkmark.circle", button: buttons.first { $0.action == "v_flightready" }, link: link, primary: true)
            CommandKey(title: L("Gear"), icon: "landinggear", button: buttons.first { $0.action == "v_toggle_landing_system" }, link: link, active: vehicle?.flight?.state?.gear == "DEPLOYED")
            CommandKey(title: "VTOL", icon: "airplane", button: buttons.first { $0.action == "v_vtol_toggle" }, link: link, active: vehicle?.flight?.state?.vtol == "DEPLOYED", status: Self.deployment(vehicle?.flight?.state?.vtol))
        }
        .padding(6).background(ThemedFrame(corner: t.corner).fill(t.panel)).overlay(ThemedFrame(corner: t.corner).stroke(t.line, lineWidth: t.lineWidth))
    }

    private var systems: some View {
        dashboardColumns {
            Panel(title: L("Power bus")) {
                ForEach(powerBus, id: \.key) { item in StatusRow(label: item.name, value: onOff(value(vehicle?.power, item.key))) }
            }
            configuration
            ActionGrid(link: link, ids: ["v_lock_all_ports", "v_unlock_all_ports"])
        } second: {
            Panel(title: "IFCS · HUD") {
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 7) {
                    ForEach(ifcs, id: \.key) { item in setting(item.key, item.name, settingWord(vehicle?.flight?.settings, item.key)) }
                }
                ActionGrid(link: link, ids: ["v_ifcs_throttle_set_normal", "v_ifcs_throttle_set_sticky"])
            }
        }
    }

    private var weaponsPage: some View {
        dashboardColumns {
            if operatorMode == "TURRET", link.controls?.groups.contains(where: { $0.name == "Seat" && !$0.buttons.isEmpty }) == true {
                Panel(title: L("Remote turrets")) { ActionGrid(link: link, group: "Seat") }
            }
            ActionGrid(link: link, ids: ["v_target_hail"])
            Panel(title: L("Weapons")) {
                if let list = weapons?.weapons, !list.isEmpty {
                    ForEach(Array(list.prefix(6).enumerated()), id: \.offset) { index, weapon in
                        StatusRow(label: "\(index + 1)  \(weapon.display ?? weapon.name ?? "—")", value: bool(weapon.readyToFire))
                    }
                } else { Text("—").foregroundStyle(t.dim) }
            }
        } second: {
            VStack(spacing: 12) {
                if link.supportsV4 { weaponHUD }
                countermeasures
                lastScan
            }
        }
    }

    private var data: some View {
        dashboardColumns {
            VStack(spacing: 12) {
                MissionPanels(link: link)
                PilotSummary(actor: telemetry?.frames?.actor)
            }
        } second: {
            lastScan
        }
    }

    private var lastScan: some View {
        Panel(title: L("Last scan")) {
            if let scan = history.first {
                HStack(spacing: 9) {
                    Image(systemName: "mappin").foregroundStyle(t.text)
                    Text(QFmt.thousands(Double(scan.value))).font(t.font(24, .bold)).monospacedDigit()
                    Text(scan.status == "unknown" ? L("Unknown") : scan.candidates.first.map { "\($0.name) ×\($0.count)" } ?? scan.headline)
                        .font(t.font(13, .semibold)).foregroundStyle(t.dim).lineLimit(1)
                }
            } else { Text("—").foregroundStyle(t.dim) }
        }
    }

    private func dashboardColumns<First: View, Second: View>(@ViewBuilder first: () -> First, @ViewBuilder second: () -> Second) -> some View {
        Group {
            if wide { HStack(alignment: .top, spacing: 16) { VStack(spacing: 12) { first() }.frame(maxWidth: .infinity); second().frame(maxWidth: .infinity) } }
            else if page == "systems" || (page == "weapons" && operatorMode != "TURRET" && link.supportsV4) {
                VStack(spacing: 12) { second(); first() }
            } else { VStack(spacing: 12) { first(); second() } }
        }
    }

    private func value(_ power: [String: Bool]?, _ key: String) -> Bool? { power?[key] ?? power?[snake(key)] }
    private func masterModeLabel(_ mode: String?) -> String {
        switch mode?.uppercased() {
        case "NAV", "NAVIGATION": return "NAV"
        case "SCM": return "SCM"
        case "STEALTH": return "STEALTH"
        default: return mode?.replacingOccurrences(of: "_", with: " ").uppercased() ?? "—"
        }
    }
    private func quantumStateLabel(_ state: String?) -> String { L(state?.uppercased() ?? "—") }
    private func quantumETA(_ seconds: Double?) -> String {
        guard let seconds, seconds.isFinite, seconds >= 0 else { return "—" }
        let value = Int(seconds)
        return value >= 3_600 ? String(format: "%d:%02d:%02d", value / 3_600, (value % 3_600) / 60, value % 60) : String(format: "%d:%02d", value / 60, value % 60)
    }
    private func quantumDistance(_ metres: Double?) -> String {
        guard let metres, metres.isFinite, metres >= 0 else { return "—" }
        if metres >= 1_000_000_000 { return Fmt.num(metres / 1_000_000_000, 1) + " Gm" }
        if metres >= 1_000_000 { return Fmt.num(metres / 1_000_000, 1) + " Mm" }
        return Fmt.num(metres / 1_000, 1) + " km"
    }
    private func snake(_ key: String) -> String { key.replacingOccurrences(of: "([a-z])([A-Z])", with: "$1_$2", options: .regularExpression).lowercased() }
    private func bool(_ value: Bool?) -> String { value.map { $0 ? L("YES") : L("NO") } ?? "—" }
    private func onOff(_ value: Bool?) -> String { value.map { $0 ? L("ON") : L("OFF") } ?? "—" }
    private func deployment(_ value: String?) -> String {
        switch value { case "RETRACTED": return L("UP"); case "DEPLOYED": return L("DOWN"); case "DEPLOYING": return L("DEPLOYING"); case "RETRACTING": return L("RETRACTING"); default: return "—" }
    }
    private func settingWord(_ values: [String: SettingValue]?, _ key: String) -> String {
        guard let value = telemetryField(values ?? [:], key) else { return "—" }
        if case .availability(let a) = value, a.enabled == true { return a.active == true ? L("ACT") : L("ARM") }
        return value.isOn ? L("ON") : L("OFF")
    }

    private let powerChannels = [(key: "shieldGenerators", name: L("Shields"), assignment: "shields", toggle: "v_power_toggle_shields"),
                                 (key: "engines", name: L("Engines"), assignment: "engine", toggle: "v_power_toggle_thrusters"),
                                 (key: "weapons", name: L("Weapons"), assignment: "weapons", toggle: "v_power_toggle_weapons")]
    private let powerBus = [(key: "powerplants", name: L("Power plant")), (key: "engines", name: L("Engines")),
                            (key: "weapons", name: L("Weapons")), (key: "coolers", name: L("Coolers")),
                            (key: "lifeSupport", name: L("Life support")), (key: "gravityGenerators", name: L("Gravity")),
                            (key: "sensors", name: L("Sensors")), (key: "shieldGenerators", name: L("Shield gen.")),
                            (key: "shieldEmitters", name: L("Shield emit."))]
    private let ifcs = [
        (key: "ifcsCoupled", name: L("Coupled")),
        (key: "ifcsEsp", name: L("ESP")),
        (key: "ifcsGravityCompensation", name: L("Grav comp")),
        (key: "ifcsGSafe", name: L("G-safe")),
        (key: "ifcsSpacebreakEnablesBoost", name: L("Brake+boost")),
        (key: "ifcsSpeedLimiter", name: L("Spd limit")),
        (key: "ifcsProximityAssist", name: L("Prox assist")),
        (key: "ifcsProximityAssistLanding", name: L("Prox land")),
        (key: "ifcsStability", name: L("Stability")),
        (key: "ifcsCore", name: L("Core")),
        (key: "ifcsWindCompensation", name: L("Wind comp")),
        (key: "ifcsCommandBehaviour", name: L("Cmd behav")),
        (key: "ifcsGSafeDisabledByBoost", name: L("G-safe/boost")),
        (key: "advancedHudEnabledScm", name: L("HUD adv SCM")),
        (key: "advancedHudEnabledNav", name: L("HUD adv NAV")),
        (key: "advancedHudLabels", name: L("HUD labels")),
        (key: "coursePrediction", name: L("Course pred")),
    ]
    private let hud = [
        (key: "gimbalsLocked", name: L("Gimbals")),
        (key: "precisionLines", name: L("Prec lines")),
        (key: "staggeredFire", name: L("Staggered")),
        (key: "useLagPips", name: L("Lag pips")),
        (key: "useSinglePips", name: L("Single pips")),
        (key: "useFadingPips", name: L("Fading pips")),
        (key: "magnifiedUi", name: L("Magnified")),
        (key: "fallbackConvergenceDistance", name: L("Fallbk conv")),
    ]

    private func settingAction(_ key: String) -> String? {
        guard link.supportsV4 else { return nil }
        switch key {
        case "advancedHudEnabledScm" where vehicle?.masterMode?.mode == "SCM",
             "advancedHudEnabledNav" where vehicle?.masterMode?.mode == "NAVIGATION":
            return "v_flight_advanced_hud_toggle"
        case "ifcsCoupled": return "v_ifcs_vector_decoupling_toggle"
        case "ifcsEsp": return "v_ifcs_toggle_esp"
        case "ifcsSpeedLimiter": return "v_ifcs_speed_limiter_toggle"
        case "gimbalsLocked": return "v_weapon_gimbals_state_toggle"
        case "ifcsGravityCompensation": return "v_ifcs_gravity_compensation_toggle"
        case "ifcsGSafe": return "v_ifcs_toggle_gforce_safety"
        case "ifcsProximityAssist": return "v_ifcs_proximity_assist_toggle"
        case "ifcsStability": return "v_ifcs_stability_toggle"
        case "ifcsCore": return "v_ifcs_core_toggle"
        case "ifcsWindCompensation": return "v_ifcs_wind_compensation_toggle"
        case "ifcsCommandBehaviour": return "v_ifcs_command_toggle"
        case "precisionLines": return "v_weapon_pip_prec_line_toggle"
        case "staggeredFire": return "v_weapon_staggered_fire_toggle"
        case "useLagPips": return "v_weapon_pip_toggle_lead_lag"
        case "useSinglePips": return "v_weapon_pip_combination_type_toggle"
        case "useFadingPips": return "v_weapon_pip_fade_toggle"
        case "magnifiedUi": return "v_weapon_ui_scale_toggle"
        default: return nil
        }
    }

    @ViewBuilder private func setting(_ key: String, _ name: String, _ word: String) -> some View {
        if let action = settingAction(key), let button = link.control(action) {
            CommandKey(title: name, icon: action == "v_ifcs_core_toggle" ? "hand.raised" : "switch.2", button: button, link: link,
                       active: word != L("OFF") && word != "—", status: word)
        } else {
            StatusRow(label: name, value: word)
        }
    }

    private var weaponHUD: some View {
        Panel(title: L("Weapon HUD")) {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 130))], spacing: 7) {
                ForEach(hud, id: \.key) { item in
                    setting(item.key, item.name, onOff(telemetryField(weapons?.settings ?? [:], item.key)))
                }
            }
        }
    }

}

/// Eases a displayed value toward the latest telemetry between packets (owner 01.12: speed and heading moved in jerks).
/// Angles go the short way round 360°; big jumps (respawn, new ship) snap instead of sweeping.
final class ValueSmoother {
    private var value: Double?
    private var last = Date()
    private let tau: Double
    private let angle: Bool
    init(tau: Double = 0.18, angle: Bool = false) { self.tau = tau; self.angle = angle }
    func step(to target: Double?, at now: Date) -> Double? {
        guard let target else { value = nil; return nil }
        guard var v = value else { value = target; last = now; return target }
        let dt = min(max(now.timeIntervalSince(last), 0), 0.5); last = now
        var d = target - v
        if angle { d = (d + 540).truncatingRemainder(dividingBy: 360) - 180 }
        if abs(d) > (angle ? 120 : max(80, abs(target) * 0.6)) { value = target; return target }
        v += d * (1 - exp(-dt / tau))
        if angle { v = (v.truncatingRemainder(dividingBy: 360) + 360).truncatingRemainder(dividingBy: 360) }
        value = v; return v
    }
}

private struct SmoothSpeed: View {
    @Environment(\.theme) private var t
    let speed: Double?
    @State private var smoother = ValueSmoother(tau: 0.15)
    var body: some View {
        TimelineView(.animation(paused: speed == nil)) { ctx in
            let v = smoother.step(to: speed, at: ctx.date)
            Text(Fmt.num(v)).font(t.font(48, .semibold, heading: true)).monospacedDigit()
        }
    }
}

private struct AndroidHeadingTape: View {
    @Environment(\.theme) private var t
    let heading: Double?
    @State private var smoother = ValueSmoother(tau: 0.15, angle: true)
    var body: some View {
        TimelineView(.animation(paused: heading == nil)) { ctx in
            let target = heading.map { ($0.truncatingRemainder(dividingBy: 360) + 360).truncatingRemainder(dividingBy: 360) }
            let h = smoother.step(to: target, at: ctx.date)
            ZStack(alignment: .top) {
                // continuous tape: marks every 5°, labels every 10°, 100° across the width
                Canvas { g, size in
                    let w = size.width, base = size.height - 1
                    let span = 100.0, perDeg = w / span
                    var axis = Path(); axis.move(to: CGPoint(x: 0, y: base)); axis.addLine(to: CGPoint(x: w, y: base))
                    g.stroke(axis, with: .color(t.line), lineWidth: 1)
                    guard let h else { return }
                    let first = Int(((h - span / 2) / 5).rounded(.down)) * 5
                    for mark in stride(from: first, through: first + Int(span) + 10, by: 5) {
                        let x = w / 2 + (Double(mark) - h) * perDeg
                        guard x >= 0, x <= w else { continue }
                        let major = mark.isMultiple(of: 10)
                        var tick = Path(); tick.move(to: CGPoint(x: x, y: base)); tick.addLine(to: CGPoint(x: x, y: base - (major ? 11 : 6)))
                        g.stroke(tick, with: .color(t.dim), lineWidth: 1)
                        if major && abs(x - w / 2) > 62 {   // as Android: no labels under the heading box
                            let degree = (mark % 360 + 360) % 360
                            g.draw(Text(compassLabel(degree)).font(t.font(9, .semibold)).foregroundColor(t.dim),
                                   at: CGPoint(x: x, y: base - 19))
                        }
                    }
                }
                .frame(height: 48)
                Text(h.map { String(format: "%.1f°", $0) } ?? "—")
                    .font(t.font(22, .bold)).monospacedDigit()
                    .padding(.horizontal, 9).padding(.vertical, 3)
                    .background(t.bg).overlay(Rectangle().stroke(t.accent, lineWidth: 1.5))
            }
            .frame(maxWidth: .infinity, minHeight: 48)
        }
    }

    private func compassLabel(_ degree: Int) -> String {
        switch degree { case 0: return "N"; case 90: return "E"; case 180: return "S"; case 270: return "W"; default: return String(degree / 10) }
    }
}

private struct VerticalMeter: View {
    @Environment(\.theme) private var t
    let fraction: Double?
    let critical: Bool
    var body: some View {
        GeometryReader { proxy in
            ZStack(alignment: .bottom) {
                Rectangle().fill(t.line)
                Rectangle().fill(critical ? t.alert : t.accent).frame(height: proxy.size.height * CGFloat(fraction ?? 0))
            }
        }
    }
}

private struct FuelLine: View {
    @Environment(\.theme) private var t
    let label: String
    let fraction: Double?
    var body: some View {
        HStack(spacing: 8) {
            Text(label).font(t.font(13)).foregroundStyle(t.dim).frame(maxWidth: .infinity, alignment: .leading)
            SegmentBar(fraction: fraction, segments: 12, low: (fraction ?? 1) < 0.15).frame(width: 110, height: 5)
            Text(Fmt.fuel(fraction)).font(t.font(14, .semibold)).monospacedDigit().frame(minWidth: 48, alignment: .trailing)
        }
    }
}

private struct StatusRow: View {
    @Environment(\.theme) private var t
    let label: String
    let value: String
    var body: some View { HStack { Text(label).font(t.font(13)).foregroundStyle(t.dim).lineLimit(1); Spacer(minLength: 6); Text(value).font(t.font(13, .semibold)).monospacedDigit().lineLimit(1) } }
}

private struct PowerKey: View {
    @Environment(\.theme) private var t
    let title: String
    let state: Bool?
    let button: ControlButton?
    let link: Link
    var hold = false
    var fullWidth = false
    var showsPowerSymbol = false
    private var enabled: Bool { link.controls?.allowed == true && button?.bound == true }
    var body: some View {
        let label = Group {
            if fullWidth {
                HStack(spacing: 10) {
                    if showsPowerSymbol { Image(systemName: "power").font(.system(size: 21, weight: .medium)) }
                    Text(title).font(t.font(15, .semibold)).lineLimit(2).minimumScaleFactor(0.7)
                    if showsPowerSymbol { Text("· " + (state.map { $0 ? L("ON") : L("OFF") } ?? "—")).font(t.font(15, .semibold)).lineLimit(1) }
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, 14)
                .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
            } else {
                Text(title).font(t.font(title.count == 1 ? 22 : 12, .semibold))
                    .frame(minWidth: 48, minHeight: 48)
            }
        }
        .foregroundStyle(enabled ? t.text : t.dim)
        .background(t.bg)
        .overlay(Rectangle().stroke(enabled ? t.accent.opacity(0.7) : t.line, lineWidth: enabled ? 1.5 : 1))
        Group {
            if hold { PowerHold(enabled: enabled, action: { if let action = button?.action { link.send(action: action) } }) { label } }
            else { Button { if let action = button?.action { link.send(action: action) } } label: { label }.buttonStyle(.plain).disabled(!enabled) }
        }
        .accessibilityLabel(title + (state.map { $0 ? " ON" : " OFF" } ?? ""))
    }
}

private struct CommandKey: View {
    @Environment(\.theme) private var t
    let title: String
    let icon: String
    let button: ControlButton?
    let link: Link
    var active = false
    var primary = false
    var status: String? = nil
    private var enabled: Bool { link.controls?.allowed == true && button?.bound == true }
    var body: some View {
        let face = VStack(spacing: 3) {
                Image(systemName: icon).font(.system(size: 18, weight: .semibold))
                Text(title.uppercased()).font(t.font(11, .semibold)).lineLimit(2).minimumScaleFactor(0.65)
                if let status { Text(status).font(t.font(12, .bold)).foregroundStyle(active ? t.accent : t.text).lineLimit(1) }
            }
            .foregroundStyle(enabled || active || primary ? t.text : t.dim).frame(maxWidth: .infinity, minHeight: 56)
            .background(active ? t.accent.opacity(0.16) : t.bg)
            .overlay(ThemedFrame(corner: t.corner).stroke(primary || active ? t.accent : t.line, lineWidth: primary ? 1.5 : 1))
            .overlay(alignment: .bottom) { Rectangle().fill(active ? t.accent : .clear).frame(height: 2) }
        if let button, button.action == "v_ifcs_core_toggle" {
            PowerHold(enabled: enabled, action: { link.send(action: button.action) }) { face }
        } else if let button, button.holdable == true, durationActions.contains(button.action) {
            face.overlay {
                if enabled { TouchDuration { link.send(action: button.action, holdMs: $0) } }
            }.accessibilityAddTraits(.isButton)
        } else {
            Button { if let button { link.send(action: button.action) } } label: { face }
                .buttonStyle(.plain).disabled(!enabled)
        }
    }
}

// Scrolling or a cancelled touch produces no action. There is no repeat or scheduled release.
private struct TouchDuration: UIViewRepresentable {
    let send: (Int) -> Void
    final class Surface: UIView {
        var send: ((Int) -> Void)?
        private var start: TimeInterval?
        override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
            guard let touch = touches.first, touch.type == .direct else { return }
            start = touch.timestamp
        }
        override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
            if let touch = touches.first, !bounds.contains(touch.location(in: self)) { start = nil }
        }
        override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) { start = nil }
        override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
            defer { start = nil }
            guard let start, let touch = touches.first, bounds.contains(touch.location(in: self)) else { return }
            let ms = Int((touch.timestamp - start) * 1000)
            send?(ms < 250 ? 0 : ms)
        }
    }
    func makeUIView(context: Context) -> Surface { Surface() }
    func updateUIView(_ view: Surface, context: Context) { view.send = send }
}

extension Link {
    func control(_ action: String) -> ControlButton? {
        controls?.groups.flatMap(\.buttons).first { $0.action == action }
    }
}

struct ActionGrid: View {
    let link: Link
    var group: String? = nil
    var ids: [String] = []

    var body: some View {
        let choices = group.map { name in link.controls?.groups.first { $0.name == name }?.buttons ?? [] }
            ?? ids.compactMap { link.control($0) }
        let buttons = choices.filter { $0.source == "game" }
        if !buttons.isEmpty {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 108), spacing: 6)], spacing: 6) {
                ForEach(buttons) { b in
                    CommandKey(title: L(b.label), icon: b.holdable == true ? "hand.point.up" : "circle",
                               button: b, link: link, status: b.holdable == true ? L("Hold") : nil)
                }
            }
        }
    }
}

private struct ConfigurationTile: View {
    @Environment(\.theme) private var t
    let title: String
    let status: String
    let icon: String
    let active: Bool
    let button: ControlButton?
    let link: Link
    private var enabled: Bool { link.controls?.allowed == true && button?.bound == true }

    var body: some View {
        Button { if let action = button?.action { link.send(action: action) } } label: {
            VStack(spacing: 3) {
                Image(systemName: icon).font(.system(size: 25, weight: .medium))
                Text(title).font(t.font(12)).foregroundStyle(t.dim)
                Text(status).font(t.font(12, .semibold)).monospacedDigit()
            }
            .foregroundStyle(active ? t.accent : (enabled ? t.text : t.dim))
            .frame(maxWidth: .infinity, minHeight: 82)
            .background(t.bg)
        }
        .buttonStyle(.plain).disabled(!enabled)
    }
}

private struct PilotSummary: View {
    @Environment(\.theme) private var t
    let actor: ActorFrame?
    var body: some View {
        Panel(title: L("Pilot")) {
            HStack(spacing: 12) {
                Readout(label: L("Health"), value: Fmt.num(actor?.vitals?.health?.current), size: 28)
                Readout(label: L("Pulse"), value: Fmt.num(actor?.vitals?.heartRate), unit: "bpm", size: 28)
                Readout(label: L("Body"), value: Fmt.num(actor?.vitals?.bodyTemperature?.current, 1), unit: "°C", size: 28)
            }
        }
    }
}
