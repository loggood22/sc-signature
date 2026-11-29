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
    /// Optional per-face charge (0...1); absent in ordinary telemetry and hidden by the UI.
    var shieldSectors: [String: Double]?
}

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

struct Frames: Codable, Hashable {
    var vehicle: VehicleFrame?
    var weapons: WeaponsFrame?
    var actor: ActorFrame?
    var forceFeedback: ForceFeedbackFrame?
    var turret: TurretFrame?
}

struct GameEventItem: Codable, Hashable { var type: String; var ago: Double? }

struct Telemetry: Codable, Hashable {
    var status: String?
    var source: String?
    var context: String?         // PC-decided: on_foot | eva | ship | vehicle | turret | seated | downed | dead | unknown
    var frames: Frames?
    var age: [String: Double]?
    var events: [GameEventItem]?

    var vehicle: VehicleState? { frames?.vehicle?.state }
    func isStale(_ frame: String, after seconds: Double = 3) -> Bool { (age?[frame] ?? .infinity) > seconds }
}

/// Mode events route between Ship, Scan and On foot.
struct FlightNavigation {
    private(set) var context: String?
    private var ship: String?
    private(set) var receivedMode = false
    private(set) var receivedTelemetry = false
    private var previousTab: String?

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
        defer { previousTab = target }
        guard target != previousTab, event.routeEdge == true else { return nil }
        if target == "scanner" {
            guard event.activity == "scanning" else { return nil }
        }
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
    var id: String { action }
}
struct ControlGroup: Codable, Hashable { var name: String; var buttons: [ControlButton] }
struct ControlsCatalogue: Codable, Hashable {
    var allowed: Bool
    var groups: [ControlGroup]
    var actionmaps: String?
}
struct CommandResult: Hashable { var action: String; var ok: Bool; var reason: String; var time: Date }

/// One incoming message.
struct Envelope: Decodable {
    var type: String
    var allowed: Bool?
    var groups: [ControlGroup]?
    var actionmaps: String?
    var action: String?
    var ok: Bool?
    var reason: String?
    var scan: ScanPayload?
    var history: [ScanPayload]?
    var telemetry: Telemetry?
    var server: String?
    var error: String?
    var tab: String?
    var activity: String?
    var routeEdge: Bool?
    var shipClass: String?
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
