import Foundation

enum DemoPlayback { case loop, tour, shot }

struct DemoShipProfile: Hashable {
    let displayName: String
    let manufacturer: String
    let className: String
    let cruiseSpeed: Double
    let boostReserve: Double
    let hydrogenFuel: Double
    let quantumFuel: Double
    let decoys: Int
    let noise: Int
}

/// Pure, seeded generator: a seed and tick always produce the same complete synthetic telemetry frame.
struct DemoTourGenerator {
    static let defaultSeed: UInt64 = 0x53435349474e
    static let ticksPerShip = 60
    static let ships = [
        DemoShipProfile(displayName: "Gatac Hyūn", manufacturer: "Gatac", className: "GAMA_Hyun", cruiseSpeed: 910, boostReserve: 0.82, hydrogenFuel: 0.88, quantumFuel: 0.72, decoys: 12, noise: 5),
        DemoShipProfile(displayName: "Drake Cutlass Black", manufacturer: "Drake", className: "DRAK_Cutlass_Black", cruiseSpeed: 720, boostReserve: 0.68, hydrogenFuel: 0.76, quantumFuel: 0.63, decoys: 18, noise: 6),
        DemoShipProfile(displayName: "Anvil Arrow", manufacturer: "Anvil", className: "ANVL_Arrow", cruiseSpeed: 1_180, boostReserve: 0.91, hydrogenFuel: 0.61, quantumFuel: 0.48, decoys: 16, noise: 4),
        DemoShipProfile(displayName: "MISC Prospector", manufacturer: "MISC", className: "MISC_Prospector", cruiseSpeed: 540, boostReserve: 0.57, hydrogenFuel: 0.83, quantumFuel: 0.79, decoys: 10, noise: 8),
    ]

    let seed: UInt64

    init(seed: UInt64 = Self.defaultSeed) { self.seed = seed }

    func telemetry(_ tick: Int) -> Telemetry {
        let safe = max(0, tick)
        let shipIndex = (safe / Self.ticksPerShip) % Self.ships.count
        return telemetry(profile: Self.ships[shipIndex], localTick: safe % Self.ticksPerShip, shipIndex: shipIndex)
    }

    func stillTelemetry(scene: String? = nil) -> Telemetry {
        var result = telemetry(profile: Self.ships[1], localTick: 31, shipIndex: 1)
        if scene == "auth" { return Telemetry(status: "unauthenticated", channel: result.channel) }
        // Only public location names from the anonymised New Babbage fixture. No identity or balance.
        if scene == "foot" {
            let names = ["Stanton System", "Stanton", "microTech", "New Babbage"]
            let location = ActorLocation(hierarchy: names.map { LocationName(displayName: $0) },
                                         jurisdiction: LocationName(displayName: "microTech"), armisticeZone: false)
            let full = Gauge(current: 100, max: 100)
            let actor = ActorFrame(vitals: Vitals(health: full, oxygen: Gauge(current: 1, max: 1),
                hunger: full, thirst: full, bodyTemperature: Gauge(current: 36.5, max: 100),
                heartRate: 62.68, gravity: 1, pressure: 1), state: ActorState(locomotion: "ON_FOOT", location: location),
                environment: ActorEnvironment(externalTemperature: 21, breathableAtmosphere: true))
            return Telemetry(status: "demo", context: "on_foot", frames: Frames(actor: actor,
                game: GameFrame(state: "IN_GAME", menuOpen: false, gameMode: "SC_Default")), channel: result.channel)
        }
        if scene == "contract" {
            result.frames?.actor?.state?.trackedContract = ActorContract(details: ContractDetails(
                title: "Delivery: Port Tressler", giverName: "Covalex",
                currentObjective: ContractObjective(text: "Deliver the package to Port Tressler"),
                objectivesCompleted: 1, objectivesTotal: 2))
            result.frames?.game = GameFrame(state: "IN_GAME")
            return result
        }
        guard var frames = result.frames, var vehicleFrame = frames.vehicle, var vehicle = vehicleFrame.state else { return result }
        vehicle.health = 0.87
        vehicle.masterMode = MasterMode(mode: "NAVIGATION", spooled: true)
        vehicle.quantumTravel = QuantumTravel(state: "ALIGNING", spoolRatio: 1, calibrationRatio: 0.64,
                                               destination: LocationName(id: nil, displayName: "ARC-L1"), etaSeconds: 200,
                                               remainingDistanceM: 21_400_000_000)
        vehicleFrame.state = vehicle
        frames.vehicle = vehicleFrame
        let debug = GameDebug(fps: 59.8, network: GameNetwork(pingMs: 42, packetLossPercent: 0.1), shardName: "Stanton Simulator")
        frames.game = GameFrame(state: "IN_GAME", menuOpen: scene == "menu", gameMode: "SC_Default",
                                debug: scene == "game" ? debug : nil)
        if ["mining", "salvage", "turret"].contains(scene ?? "") { frames.actor?.state?.operatorMode = scene?.uppercased() }
        if scene == "performance" {
            frames.game?.debug = GameDebug(fps: 60, network: GameNetwork(pingMs: 42, bitsPerSecondIn: 240000,
                bitsPerSecondOut: 84000), frameTimeMs: 16.7, mainThreadMs: 9, renderThreadMs: 11, gpuMs: 14,
                vram: VideoMemory(usedMb: 8120, budgetMb: 12000),
                server: ServerPerformance(fps: 30, minFrameTimeMs: 29, maxFrameTimeMs: 49, hitchCount: 2),
                universeTimeUnixMs: 30928536000000)
        }
        if scene == "mission" || scene == "data" {
            frames.header = FrameHeader(gameTimeUnixMs: 1795000000000)
            frames.actor?.state?.missions = [
                ContractDetails(title: "Delivery", giverName: "Covalex", currentObjective: ContractObjective(text: "Deliver to Port Tressler"),
                    objectivesCompleted: 1, objectivesTotal: 3, endsAtUnixMs: 1795002520000, contractId: "a", status: "tracked",
                    reward: "12500", systems: ["Stanton"],
                    blueprints: [MissionBlueprint(id: "87e05846-69fd-4328-a809-5fd78c31c86c", name: "Aves Arms")]),
                ContractDetails(title: "Patrol", currentObjective: ContractObjective(text: "Reach the beacon"),
                    contractId: "b", status: "active"),
                ContractDetails(title: "Survey", contractId: "c", status: "done", reputation: "50")]
        }
        if scene == "activity" {
            frames.activity = [ActivityItem(time: "09:41:00", kind: "hangar"),
                               ActivityItem(time: "09:34:07", kind: "shop", detail: "MedPen · 100 aUEC · Success")]
        }
        result.frames = frames
        return result
    }

    func telemetry(profile: DemoShipProfile, localTick: Int, shipIndex: Int = 0) -> Telemetry {
        let tick = min(Self.ticksPerShip - 1, max(0, localTick))
        let seconds = Double(tick) / 10
        let lowSpeed = 22 + 18 * unit(shipIndex * 17 + 4)
        let cruise = profile.cruiseSpeed * (0.96 + unit(shipIndex * 17 + 3) * 0.06)
        let speed: Double
        if tick < 20 { speed = mix(lowSpeed, cruise, smooth(Double(tick) / 19)) }
        else if tick < 40 { speed = cruise * (1 + 0.025 * sin(Double(tick - 20) / 19 * .pi)) }
        else { speed = mix(cruise, lowSpeed * 0.72, smooth(Double(tick - 40) / 19)) }

        let hitSector = Int(((seed ^ (UInt64(shipIndex) &* 0x9E37)) >> 3) % 4)
        let depth = 0.42 + 0.08 * unit(shipIndex * 17 + 8)
        let sectorNames = ["fore", "starboard", "aft", "port"]
        var shields: [String: Double] = [:]
        for (index, sector) in sectorNames.enumerated() {
            let value: Double
            if index == hitSector { value = shieldHit(tick, floor: depth) }
            else if (index - hitSector + 4) % 4 == 1 || (index - hitSector + 4) % 4 == 3 {
                value = shieldHit(tick, floor: 0.76 + 0.05 * unit(shipIndex * 17 + index + 20))
            } else { value = 0.97 + 0.015 * sin((seconds + Double(index)) * 0.7) }
            shields[sector] = min(1, max(0.35, value))
        }

        var annunciators = Dictionary(uniqueKeysWithValues:
            ["pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl"].map { ($0, "NOMINAL") })
        let quantumState: String
        let spool: Double
        let calibration: Double
        let eta: Double
        let distance: Double
        switch tick {
        case 0...7: quantumState = "OFF"; spool = 0; calibration = 0; eta = 0; distance = 0
        case 8...15: quantumState = "IDLE"; spool = 0; calibration = 0; eta = 0; distance = 12_345_678
        case 16...25:
            quantumState = "ALIGNING"; spool = Double(tick - 16) / 9; calibration = Double(tick - 16) / 12
            eta = 42; distance = 12_345_678
        case 26...40:
            quantumState = "TRAVELING"; spool = 1; calibration = 1
            eta = Double(41 - tick) * 3; distance = Double(41 - tick) / 15 * 12_345_678
        case 41...50:
            quantumState = "COOLDOWN"; spool = 0; calibration = Double(50 - tick) / 9
            eta = 0; distance = 0
        default: quantumState = "IDLE"; spool = 0; calibration = 0; eta = 0; distance = 0
        }
        annunciators["qdrv"] = quantumState == "OFF" ? "OFF" : "NOMINAL"
        annunciators["shld"] = (22...42).contains(tick) ? "MINOR_ON" : "NOMINAL"
        annunciators["hit"] = (21...25).contains(tick) ? "MAJOR_ON" : "NOMINAL"
        let boostOn = (13...23).contains(tick)
        let boostDrain = boostOn ? Double(tick - 13) * 0.018 : 0
        let boostReserve = min(1, max(0.24, profile.boostReserve - boostDrain + 0.025 * sin(seconds)))
        let instruments = Instruments(
            speed: speed,
            hydrogenFuel: min(1, max(0, profile.hydrogenFuel - Double(tick) * 0.00012)),
            quantumFuel: min(1, max(0, profile.quantumFuel - Double(tick) * 0.000025)),
            gMeter: Gauge(current: 1 + 1.35 * sin(Double(tick) / 59 * .pi), max: 9),
            boost: Boost(engaged: boostOn, output: boostOn ? 0.88 : 0, reserves: boostReserve, critical: false),
            altitude: 1_420 + 90 * sin(seconds * 0.8 + Double(shipIndex)),
            radarAltitude: 335 + 45 * sin(seconds * 0.55 + Double(shipIndex)),
            verticalSpeedIndicator: 12 * cos(seconds * 0.8 + Double(shipIndex)),
            atmosphericDensity: 0.42,
            heading: (42 + Double(shipIndex) * 73 + seconds * 3.2).truncatingRemainder(dividingBy: 360),
            inSpace: false)
        let settings: [String: SettingValue] = [
            "ifcsCoupled": .availability(.init(enabled: true, active: true)),
            "ifcsEsp": .availability(.init(enabled: true, active: true)),
            "ifcsGSafe": .availability(.init(enabled: true, active: true)),
            "ifcsGravityCompensation": .flag(true),
            "ifcsSpacebreakEnablesBoost": .flag(true),
            "ifcsProximityAssistLanding": .flag(true),
            "ifcsStability": .flag(true),
            "ifcsCore": .flag(false),
            "ifcsWindCompensation": .flag(true),
            "ifcsCommandBehaviour": .flag(true),
            "ifcsGSafeDisabledByBoost": .flag(false),
            "advancedHudEnabledScm": .flag(true),
            "advancedHudEnabledNav": .flag(true),
            "advancedHudLabels": .flag(false),
            "coursePrediction": .flag(true),
            "flightLightAmplification": .flag(true),
            "ifcsSpeedLimiter": .availability(.init(enabled: true, active: false)),
            "ifcsProximityAssist": .availability(.init(enabled: true, active: true)),
        ]
        let vehicle = VehicleState(
            name: profile.displayName, className: profile.className, manufacturer: profile.manufacturer,
            displayName: profile.displayName, manufacturerCode: nil, manufacturerName: profile.manufacturer,
            theme: nil, type: "SPACESHIP", lightsEnabled: true,
            doors: Doors(openState: "CLOSED", lockState: "LOCKED"), annunciators: annunciators,
            flight: Flight(state: FlightState(isLanded: false, gear: "RETRACTED", vtol: "RETRACTED", transformation: nil),
                           settings: settings, instruments: instruments),
            power: ["powerplants": true, "engines": true, "weapons": true, "coolers": true,
                    "lifeSupport": true, "gravityGenerators": true, "sensors": true,
                    "shieldGenerators": true, "shieldEmitters": true],
            shieldSectors: shields, shields: Shields(level: shields.values.reduce(0, +) / Double(shields.count), faces: sectorNames.compactMap { shields[$0] }),
            health: 0.94, masterMode: MasterMode(mode: tick < 20 ? "NAVIGATION" : tick < 40 ? "SCM" : "STEALTH", spooled: spool > 0),
            quantumTravel: QuantumTravel(state: quantumState, spoolRatio: spool, calibrationRatio: calibration, destination: LocationName(id: nil, displayName: "ARC-L1"), etaSeconds: eta, remainingDistanceM: distance))
        let weapons = WeaponsFrame(
            settings: ["gimbalsLocked": true, "precisionLines": false, "staggeredFire": true, "useLagPips": false, "useSinglePips": true, "useFadingPips": false, "magnifiedUi": true, "fallbackConvergenceDistance": false],
            presetIndex: 1, presetName: "Primary",
            weapons: [Weapon(name: "CF-337_Panther", display: "Panther repeater S3", isPowered: true, readyToFire: true, containedInPreset: true)],
            countermeasures: [Countermeasure(type: "DECOY", amount: profile.decoys), Countermeasure(type: "NOISE", amount: profile.noise)])
        let actor = ActorFrame(
            vitals: Vitals(health: Gauge(current: 100, max: 100), oxygen: Gauge(current: 100, max: 100),
                           hunger: Gauge(current: 68, max: 100), thirst: Gauge(current: 57, max: 100),
                           bodyTemperature: Gauge(current: 36.8, max: 42), heartRate: 72 + 5 * sin(seconds * 0.9),
                           gravity: 1, pressure: 1, intoxicationLevel: 0),
            state: ActorState(locomotion: "SEATED", crewRole: "PILOT", seatName: "Pilot seat", seatDisplay: "Pilot Seat", uecBalance: nil,
                              operatorMode: "FLIGHT", location: ActorLocation(hierarchy: [LocationName(id: nil, displayName: "Stanton"), LocationName(id: nil, displayName: "Crusader")], jurisdiction: LocationName(id: nil, displayName: "Crusader Security"), armisticeZone: false), trackedContract: ActorContract(details: ContractDetails(title: "Demo delivery", giverName: "Covalex", currentObjective: ContractObjective(text: "Deliver the package"), objectivesCompleted: 1, objectivesTotal: 3, endsAtUnixMs: nil)), crimeStat: 2, playerName: "Demo Pilot"),
            environment: ActorEnvironment(externalTemperature: -12.5, ambientRadiationRate: 0.02 + 0.006 * sin(seconds), breathableAtmosphere: false))
        return Telemetry(status: "demo", source: "on-device synthetic demo", context: "ship",
                         frames: Frames(vehicle: VehicleFrame(state: vehicle), weapons: weapons, actor: actor),
                         age: ["vehicle": 0.05, "weapons": 0.05, "actor": 0.05],
                         events: [GameEventItem(type: "ACTOR_ENTER_SEAT", ago: seconds)], channel: ChannelInfo(channel: "LIVE", version: "5.0.205.33738"))
    }

    private func shieldHit(_ tick: Int, floor: Double) -> Double {
        if tick < 18 { return 0.98 }
        if tick <= 24 { return mix(0.98, floor, smooth(Double(tick - 18) / 6)) }
        if tick <= 51 { return mix(floor, 0.96, smooth(Double(tick - 24) / 27)) }
        return mix(0.96, 0.98, smooth(Double(tick - 51) / 8))
    }

    private func smooth(_ value: Double) -> Double {
        let x = min(1, max(0, value)); return x * x * (3 - 2 * x)
    }
    private func mix(_ a: Double, _ b: Double, _ t: Double) -> Double { a + (b - a) * t }
    private func unit(_ key: Int) -> Double {
        var z = seed &+ UInt64(bitPattern: Int64(key)) &* 0x9E3779B97F4A7C15
        z = (z ^ (z >> 30)) &* 0xBF58476D1CE4E5B9
        z = (z ^ (z >> 27)) &* 0x94D049BB133111EB
        z ^= z >> 31
        return Double(z >> 11) / Double(UInt64(1) << 53)
    }
}

/// Synthetic data made on the iPad itself; it never reads a PC, network or captured session.
final class DemoFeed {
    var onScan: ((ScanPayload) -> Void)?
    var onTelemetry: ((Telemetry) -> Void)?
    private var timer: Timer?
    private var tick = 0
    private let playback: DemoPlayback
    private let generator: DemoTourGenerator
    private let fixedProfile: DemoShipProfile
    private let contractEndsAtUnixMs: Int64

    init() {
        let defaults = UserDefaults.standard
        playback = defaults.bool(forKey: "demoShot") ? .shot : defaults.bool(forKey: "demoTour") ? .tour : .loop
        let seed = (defaults.object(forKey: "demoSeed") as? NSNumber)?.uint64Value ?? DemoTourGenerator.defaultSeed
        generator = DemoTourGenerator(seed: seed)
        let maker = defaults.string(forKey: "demoManufacturer") ?? "Drake"
        let ship = defaults.string(forKey: "demoShip") ?? "Drake Cutlass Black"
        fixedProfile = DemoShipProfile(displayName: ship, manufacturer: maker,
            className: "\(maker.uppercased().prefix(4))_\(ship.replacingOccurrences(of: " ", with: "_"))",
            cruiseSpeed: 720, boostReserve: 0.68, hydrogenFuel: 0.76, quantumFuel: 0.63, decoys: 18, noise: 6)
        contractEndsAtUnixMs = Int64(Date().timeIntervalSince1970 * 1000) + 42 * 60 * 1000
    }

    static let sampleScans: [ScanPayload] = {
        func c(_ name: String, _ count: Int, _ base: Int, _ category: String = "ship") -> Candidate {
            let label = category == "ship" ? "ship rock" : category == "ground" ? "ground / ROC" : "wreck / debris"
            return Candidate(name: name, count: count, base: base, category: category, categoryLabel: label, exact: true,
                             expected: count * base, note: nil, detail: "\(base) × \(count) = \(count * base) · \(label)")
        }
        return [
            ScanPayload(value: 10755, status: "exact", headline: "Gold ×3", candidates: [c("Gold", 3, 3585)], more: 0, time: 0),
            ScanPayload(value: 6800, status: "exact", headline: "Lindinium ×2 · or Wreck debris S ×4",
                        candidates: [c("Lindinium", 2, 3400), c("Wreck debris S", 4, 1700, "debris")], more: 0, time: 0),
            ScanPayload(value: 8570, status: "exact", headline: "Aluminium ×2", candidates: [c("Aluminium", 2, 4285)], more: 0, time: 0),
            ScanPayload(value: 12000, status: "exact", headline: "ROC deposit ×3", candidates: [c("ROC deposit", 3, 4000, "ground"), c("Hand deposit", 4, 3000, "ground")], more: 0, time: 0),
            ScanPayload(value: 6340, status: "exact", headline: "Quantainium ×2", candidates: [c("Quantainium", 2, 3170)], more: 0, time: 0),
            ScanPayload(value: 12345, status: "unknown", headline: "unknown signature 12345", candidates: [], more: 0, time: 0),
        ]
    }()

    var initialScans: [ScanPayload] { playback == .shot ? Array(Self.sampleScans.prefix(2)) : Self.sampleScans }

    func start() {
        emitScan()
        onTelemetry?(frame(0))
        guard playback != .shot else { return }
        timer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in self?.step() }
    }

    func stop() { timer?.invalidate(); timer = nil }

    private func emitScan() {
        var scan = initialScans[playback == .shot ? 0 : (tick / 40) % initialScans.count]
        scan.time = Date().timeIntervalSince1970
        onScan?(scan)
    }

    private func step() {
        tick += 1
        if tick % 40 == 0 { emitScan() }
        onTelemetry?(frame(tick))
    }

    private func frame(_ tick: Int) -> Telemetry {
        var result: Telemetry
        switch playback {
        case .tour: result = generator.telemetry(tick)
        case .shot: result = generator.stillTelemetry(scene: UserDefaults.standard.string(forKey: "liveShot"))
        case .loop: result = generator.telemetry(profile: fixedProfile, localTick: tick % DemoTourGenerator.ticksPerShip)
        }
        result = withDemoContractEnd(result)
        if let forced = UserDefaults.standard.string(forKey: "cautionDemo")?.lowercased(),
           ["prox", "misl"].contains(forced), var frames = result.frames, var vehicle = frames.vehicle?.state {
            var values = Dictionary(uniqueKeysWithValues: (vehicle.annunciators ?? [:]).keys.map { ($0, "NOMINAL") })
            values[forced] = "MAJOR_FLASHING"
            vehicle.annunciators = values
            frames.vehicle = VehicleFrame(state: vehicle)
            result.frames = frames
        }
        return result
    }

    private func withDemoContractEnd(_ telemetry: Telemetry) -> Telemetry {
        var result = telemetry
        guard var frames = result.frames, var actor = frames.actor, var state = actor.state,
              var contract = state.trackedContract, var details = contract.details else { return result }
        details.endsAtUnixMs = contractEndsAtUnixMs
        contract.details = details
        state.trackedContract = contract
        actor.state = state
        frames.actor = actor
        result.frames = frames
        return result
    }
}
