import Foundation

// JSON sent by the PC client (sc_signature/lanserver.py). Keys arrive in
// snake_case and are decoded with .convertFromSnakeCase. Every field is
// optional: the game may leave frames out, and older/newer PCs may differ.

struct Candidate: Codable, Hashable {
    var name: String
    var count: Int
    var base: Int
    var category: String
    var categoryLabel: String?
    var exact: Bool
    var expected: Int?
    var note: String?
    var detail: String?
}

/// For a number the table cannot decode: the closest group sums (shown under "Unknown signature", not a decoding).
struct Nearest: Codable, Hashable {
    var name: String
    var count: Int
    var expected: Int
    var diff: Int
    var categoryLabel: String?
}

/// One chip from the row above the crosshair (scan = location pin; IR/EM/CS = target's emissions).
struct ChipInfo: Codable, Hashable {
    var icon: String
    var label: String?
    var value: Int?
}

struct ScanPayload: Codable, Hashable {
    var value: Int
    var status: String          // exact | near | unknown
    var headline: String
    var candidates: [Candidate]
    var more: Int?
    var time: Double
    var readHow: String? = nil   // "repaired": the PC corrected one confused digit to fit the table
    var chips: [ChipInfo]? = nil
    var nearest: [Nearest]? = nil

    var date: Date { Date(timeIntervalSince1970: time) }
}

struct Gauge: Codable, Hashable {
    var current: Double?
    var max: Double?
    var fraction: Double? {
        guard let c = current, let m = max, m > 0 else { return nil }
        return Swift.max(0, Swift.min(1, c / m))
    }
}

struct Availability: Codable, Hashable {
    var enabled: Bool?
    var active: Bool?
}

/// Flight settings mix `Availability` objects and plain bools.
enum SettingValue: Codable, Hashable {
    case flag(Bool)
    case availability(Availability)

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let b = try? c.decode(Bool.self) { self = .flag(b) } else { self = .availability(try c.decode(Availability.self)) }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .flag(let b): try c.encode(b)
        case .availability(let a): try c.encode(a)
        }
    }

    var isOn: Bool {
        switch self {
        case .flag(let b): return b
        case .availability(let a): return (a.enabled ?? false) && (a.active ?? false)
        }
    }
}

struct Boost: Codable, Hashable { var engaged: Bool?; var output: Double?; var reserves: Double?; var critical: Bool? }

struct Instruments: Codable, Hashable {
    var speed: Double?
    var hydrogenFuel: Double?
    var quantumFuel: Double?
    var gMeter: Gauge?
    var boost: Boost?
    var altitude: Double?
    var radarAltitude: Double?
    var verticalSpeedIndicator: Double?
    var atmosphericDensity: Double?
    var heading: Double?
    var inSpace: Bool?          // the game sends FLT_MAX altitudes in space; the PC turns that into this flag
}

struct FlightState: Codable, Hashable { var isLanded: Bool?; var gear: String?; var vtol: String?; var transformation: String? }

struct Flight: Codable, Hashable {
    var state: FlightState?
    var settings: [String: SettingValue]?
    var instruments: Instruments?
}

struct Doors: Codable, Hashable { var openState: String?; var lockState: String? }

func telemetryField<V>(_ d: [String: V], _ key: String) -> V? {
    // keys may arrive camelCased by the decoder or as snake_case
    if let v = d[key] { return v }
    let snake = key.reduce(into: "") { s, ch in
        if ch.isUppercase { s += "_" + ch.lowercased() } else { s.append(ch) }
    }
    return d[snake]
}

struct VehicleState: Codable, Hashable {
    var name: String?            // internal, e.g. "GAMA_Hyun_947999705296"
    var className: String?       // e.g. "GAMA_Hyun"
    var manufacturer: String?    // empty in LIVE 4.10
    var displayName: String?     // added by the PC: "Hyun"
    var manufacturerCode: String?
    var manufacturerName: String?   // added by the PC: "Gatac Manufacture"
    var theme: String?           // added by the PC: theme id from the class prefix
    var type: String?
    var lightsEnabled: Bool?
    var doors: Doors?
    var annunciators: [String: String]?
    var flight: Flight?
    var power: [String: Bool]?
    /// Legacy per-face charge (0...1). LIVE 5.0 supplies shields.faces.
    var shieldSectors: [String: Double]?
    var shields: Shields? = nil
    var health: Double? = nil
    var masterMode: MasterMode? = nil
    var quantumTravel: QuantumTravel? = nil
}
struct Shields: Codable, Hashable { var level: Double?; var faces: [Double]? }
struct MasterMode: Codable, Hashable { var mode: String?; var spooled: Bool? }
struct LocationName: Codable, Hashable { var id: String?; var displayName: String? }
struct QuantumTravel: Codable, Hashable { var state: String?; var spoolRatio: Double?; var calibrationRatio: Double?; var destination: LocationName?; var etaSeconds: Double?; var remainingDistanceM: Double? }

struct VehicleFrame: Codable, Hashable { var state: VehicleState? }

struct Weapon: Codable, Hashable {
    var name: String?
    var display: String?         // added by the PC: "Neutron Repeater S3 · MaxOx"
    var isPowered: Bool?
    var readyToFire: Bool?
    var containedInPreset: Bool?
}
struct Countermeasure: Codable, Hashable { var type: String?; var amount: Int? }

struct WeaponsFrame: Codable, Hashable {
    var settings: [String: Bool]?
    var presetIndex: Int?
    var presetName: String?
    var weapons: [Weapon]?
    var countermeasures: [Countermeasure]?
}

struct Vitals: Codable, Hashable {
    var health: Gauge?
    var oxygen: Gauge?
    var hunger: Gauge?
    var thirst: Gauge?
    var bodyTemperature: Gauge?
    var heartRate: Double?
    var gravity: Double?
    var pressure: Double?
    var intoxicationLevel: Int?
}

struct ActorState: Codable, Hashable {
    var locomotion: String?
    var crewRole: String?
    var seatName: String?        // internal, e.g. "GAMA_HYUN_PILOT_SEAT_947999705341"
    var seatDisplay: String?     // added by the PC: "Pilot Seat"
    var uecBalance: Int64?
    var operatorMode: String? = nil
    var location: ActorLocation? = nil
    var trackedContract: ActorContract? = nil
    var crimeStat: Int? = nil
    var playerName: String? = nil
    var missions: [ContractDetails]? = nil
}
struct ActorLocation: Codable, Hashable { var hierarchy: [LocationName]?; var jurisdiction: LocationName?; var armisticeZone: Bool?
    var logArmistice: Bool? = nil
    var monitored: Bool? = nil
    var privateProperty: Bool? = nil
}
struct ContractObjective: Codable, Hashable { var text: String? }
struct ContractDetails: Codable, Hashable { var title: String?; var giverName: String?; var currentObjective: ContractObjective?; var objectivesCompleted: Int?; var objectivesTotal: Int?; var endsAtUnixMs: Int64?
    var contractId: String? = nil
    var status: String? = nil
    var revision: Int64? = nil
    var reputation: String? = nil
    var result: String? = nil
    var objectiveState: String? = nil
    var reward: String? = nil
    var systems: [String]? = nil
    var missionType: String? = nil
    var blueprints: [MissionBlueprint]? = nil
}
struct ActorContract: Codable, Hashable { var details: ContractDetails?
    var revision: Int64? = nil
}
struct ActorEnvironment: Codable, Hashable { var externalTemperature: Double?; var ambientRadiationRate: Double?; var breathableAtmosphere: Bool? }
struct ActorFrame: Codable, Hashable { var vitals: Vitals?; var state: ActorState?; var environment: ActorEnvironment? }

struct AxisFeedback: Codable, Hashable { var resistance: Double?; var damping: Double? }
struct FeedbackAxes: Codable, Hashable { var x: AxisFeedback?; var y: AxisFeedback?; var z: AxisFeedback? }
struct ForceFeedbackFrame: Codable, Hashable {
    var angular: FeedbackAxes?
    var linear: FeedbackAxes?
    var gunfire: Double?
    var stickShaker: Double?
}
struct TurretFrame: Codable, Hashable { var lightAmplification: Bool? }

struct FrameHeader: Codable, Hashable {
    var gameTimeUnixMs: Int64? = nil
}
struct ActivityItem: Codable, Hashable {
    var time: String? = nil
    var kind: String? = nil
    var detail: String? = nil
}
struct LogQuantum: Codable, Hashable {
    var target: String? = nil
    var fuelRequested: Bool? = nil
    var phase: String? = nil
}
struct MissionBlueprint: Codable, Hashable {
    var id: String? = nil
    var name: String? = nil
}
struct VideoMemory: Codable, Hashable {
    var usedMb: Int64? = nil
    var budgetMb: Int64? = nil
}
struct ServerPerformance: Codable, Hashable {
    var fps: Double? = nil
    var minFrameTimeMs: Double? = nil
    var maxFrameTimeMs: Double? = nil
    var hitchCount: Int64? = nil
}

struct GameNetwork: Codable, Hashable { var pingMs: Double?; var packetLossPercent: Double?
    var bitsPerSecondIn: Int64? = nil
    var bitsPerSecondOut: Int64? = nil
}
struct GameDebug: Codable, Hashable { var fps: Double?; var network: GameNetwork?; var shardName: String?
    var frameTimeMs: Double? = nil
    var mainThreadMs: Double? = nil
    var renderThreadMs: Double? = nil
    var gpuMs: Double? = nil
    var vram: VideoMemory? = nil
    var server: ServerPerformance? = nil
    var universeTimeUnixMs: Int64? = nil
}
struct GameFrame: Codable, Hashable {
    var state: String?
    var menuOpen: Bool?
    var gameMode: String?
    var debug: GameDebug?
    var logShard: String? = nil
    var phase: String? {
        if menuOpen == true || state == "FRONT_END" { return "MENU" }
        return state == "LOADING" || state == "IN_GAME" ? state : nil
    }
}

extension QuantumTravel {
    var phase: String? {
        if state == "IDLE", let spoolRatio, spoolRatio > 0, spoolRatio < 1 { return "SPOOLING" }
        return state
    }
}

struct Frames: Codable, Hashable {
    var vehicle: VehicleFrame?
    var weapons: WeaponsFrame?
    var actor: ActorFrame?
    var forceFeedback: ForceFeedbackFrame?
    var turret: TurretFrame?
    var game: GameFrame? = nil
    var header: FrameHeader? = nil
    var logQuantum: LogQuantum? = nil
    var activity: [ActivityItem]? = nil
    var transformKnown: Bool? = nil
}

struct GameEventItem: Codable, Hashable { var type: String; var ago: Double? }

struct Telemetry: Codable, Hashable {
    var status: String?
    var source: String?
    var context: String?         // PC-decided: on_foot | eva | ship | vehicle | turret | seated | downed | dead | unknown
    var frames: Frames?
    var age: [String: Double]?
    var events: [GameEventItem]?
    var channel: ChannelInfo? = nil

    func gameDate(at now: Date, received: Date?) -> Date {
        guard let ms = frames?.header?.gameTimeUnixMs, ms > 0 else { return now }
        let elapsed = max(0, now.timeIntervalSince(received ?? now)) + (age?["header"] ?? 0)
        return Date(timeIntervalSince1970: Double(ms) / 1000 + elapsed)
    }

    var vehicle: VehicleState? { frames?.vehicle?.state }
    func isStale(_ frame: String, after seconds: Double = 3) -> Bool { (age?[frame] ?? .infinity) > seconds }
}
struct ChannelInfo: Codable, Hashable { var channel: String?; var version: String? }

extension ChannelInfo {
    /// Compact, stable build badge for the header: `LIVE 4.10`, `PTU 5.0`.
    var shortLabel: String {
        let name = channel == "auto" ? "AUTO" : (channel?.isEmpty == false ? channel! : "AUTO")
        let majorMinor = version?.split(separator: ".").prefix(2).joined(separator: ".")
        return [name, majorMinor].compactMap { $0 }.joined(separator: " ")
    }
}

/// Mode events route between Ship, Scan and On foot.
struct FlightNavigation {
    private(set) var context: String?
    private var ship: String?
    private(set) var receivedMode = false
    private(set) var receivedTelemetry = false
    private(set) var previousTab: String?
    private(set) var previousOperator: String?

    var shipPage: String {
        ["TURRET", "MISSILE"].contains(previousOperator ?? "") ? "weapons" : "overview"
    }

    static func follows(_ target: String, previous: String?, auto: Bool) -> Bool {
        auto || (previous != nil && (target == "body") != (previous == "body"))
    }

    mutating func updateTelemetry(_ frame: Telemetry?) {
        if frame?.context == "unknown", ship != nil,
           let age = frame?.age?["vehicle"], age > 3, age <= 5 { return }
        receivedTelemetry = frame != nil
        context = frame?.context
        ship = ["ship", "vehicle", "seated", "turret"].contains(context ?? "") ? frame?.vehicle?.className : nil
    }

    mutating func updateMode(_ event: Envelope) -> String? {
        guard event.type == "mode" else { return nil }
        receivedMode = true
        guard let target = event.tab, ["ship", "scanner", "body"].contains(target) else { return nil }
        let first = previousTab == nil
        defer { previousTab = target; previousOperator = event.operator }
        // Android freshRouteEdge: an explicit `routeEdge: false` never routes; an unmarked edge counts except the
        // first mode after (re)connect (older PCs replay the current mode); the scanner needs a positive SCN edge.
        guard target != previousTab || event.operator != previousOperator, event.routeEdge != false else { return nil }
        if target == "scanner" {
            guard event.routeEdge == true, event.operator == "SCANNING" || event.activity == "scanning" else { return nil }
        }
        guard event.routeEdge == true || !first else { return nil }
        return target
    }
}

struct ControlButton: Codable, Hashable, Identifiable {
    var action: String
    var label: String
    var binding: String
    var bound: Bool
    var source: String
    var hint: String?
    var holdable: Bool? = nil
    var id: String { action }
}
struct ControlGroup: Codable, Hashable { var name: String; var buttons: [ControlButton] }
struct ControlsCatalogue: Codable, Hashable {
    var allowed: Bool
    var groups: [ControlGroup]
    var actionmaps: String?
}
struct CommandResult: Hashable { var action: String; var ok: Bool; var reason: String; var time: Date }

// v2 and v3 heartbeats carry a status string under the same key as full frames.
enum TelemetryPayload: Decodable {
    case frame(Telemetry)
    case status(String)

    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer()
        if let word = try? value.decode(String.self) { self = .status(word) }
        else { self = .frame(try value.decode(Telemetry.self)) }
    }
}

/// One incoming message.
struct Envelope: Decodable {
    var type: String
    var v: Int? = nil
    var allowed: Bool?
    var groups: [ControlGroup]?
    var actionmaps: String?
    var action: String?
    var ok: Bool?
    var reason: String?
    var scan: ScanPayload?
    var history: [ScanPayload]?
    var telemetry: TelemetryPayload?
    var server: String?
    var error: String?
    var tab: String?
    var activity: String?
    var `operator`: String?
    var routeEdge: Bool?
    var shipClass: String?
    var available: [ChannelInfo]?
    var active: ChannelInfo?
    // login (docs/PROTOCOL.md "Connection")
    var nonce: String?
    var pairing: Bool?
    var device: String?
    var token: String?
    var proof: String?
}

enum Wire {
    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()
}

// MARK: - formatting

enum Fmt {
    /// Times always on the 24-hour clock (15:06), whatever the device's region says.
    static func clock(_ d: Date, seconds: Bool = false) -> String {
        let f = DateFormatter()
        f.locale = posix
        f.dateFormat = seconds ? "HH:mm:ss" : "HH:mm"
        return f.string(from: d)
    }

    /// The UI is English: always "0.9", never "0,9" from the device's Russian locale.
    static let posix = Locale(identifier: "en_\u{55}\u{53}_POSIX")

    static func num(_ v: Double?, _ digits: Int = 0) -> String {
        guard let v, v.isFinite else { return "—" }
        return v.formatted(.number.precision(.fractionLength(digits)).grouping(.automatic).locale(Self.posix))
    }

    /// Fuel values: the schema says only "float". Values in 0…1 are shown as percent.
    /// Gauges with max 1 are fractions (oxygen in LIVE 4.10): show them as percent.
    static func gauge(_ g: Gauge?) -> String {
        guard let c = g?.current else { return "—" }
        if let m = g?.max, abs(m - 1) < 0.0001 { return "\(Int((c * 100).rounded())) %" }
        return num(c)
    }

    static func fuel(_ v: Double?) -> String {
        guard let v, v.isFinite else { return "—" }
        return v <= 1.0001 ? "\(Int((v * 100).rounded())) %" : num(v, 1)
    }

    static func fuelFraction(_ v: Double?) -> Double? {
        guard let v, v.isFinite, v <= 1.0001 else { return nil }
        return max(0, min(1, v))
    }

    static func words(_ s: String?) -> String {
        guard let s, !s.isEmpty else { return "—" }
        return s.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

let durationActions: Set<String> = ["foip_viewownplayer", "v_scanning_trigger_scan", "v_ifcs_speed_limiter_down", "v_ifcs_speed_limiter_up"]
