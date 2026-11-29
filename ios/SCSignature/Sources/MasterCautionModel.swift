import Foundation

/// Pure decision model shared by the master-caution overlay and its tests.
enum MasterCautionSeverity: Int, Equatable {
    case minor = 1
    case major = 2
}

enum MasterCautionPattern: Equatable { case zebra, solidCorners }

struct MasterCautionPalette: Equatable {
    let main: UInt32
    let stripe: UInt32
    let plaque: UInt32
}

struct MasterCautionPresentation: Equatable {
    let severity: MasterCautionSeverity
    /// Telemetry annunciator key. The view turns it into a localized label.
    let annunciator: String
    let striped: Bool
    let flashes: Bool
    let thicknessMillimeters: Double
    let pattern: MasterCautionPattern
    let labelPoints: Double
}

enum MasterCautionModel {
    /// Stable order avoids a label jumping at equal severity.
    static let priority = ["prox", "misl", "shld", "hit"]
    static let colorStyles = ["red", "yellow_black", "white", "turquoise", "ship"]

    static func colorStyle(_ value: String?) -> String {
        guard let value, colorStyles.contains(value) else { return "red" }
        return value
    }

    static func palette(_ value: String?, shipAccent: UInt32 = 0xA9C7E3) -> MasterCautionPalette {
        let main: UInt32
        switch colorStyle(value) {
        case "yellow_black": main = 0xF2C14E
        case "white": main = 0xF4F4F4
        case "turquoise": main = 0x27D7D0
        case "ship": main = shipAccent
        default: main = 0xEA1F1A
        }
        return MasterCautionPalette(main: main, stripe: 0x111820, plaque: 0x111820)
    }

    private static func result(_ severity: MasterCautionSeverity, _ key: String) -> MasterCautionPresentation {
        MasterCautionPresentation(severity: severity, annunciator: key, striped: key == "misl",
                                  flashes: true, thicknessMillimeters: 5,
                                  pattern: key == "misl" ? .zebra : .solidCorners,
                                  labelPoints: 34)
    }

    static func presentation(for annunciators: [String: String]?) -> MasterCautionPresentation? {
        guard let annunciators else { return nil }

        if let key = first(in: annunciators, matching: { $0.hasPrefix("MAJOR_") }) {
            return result(.major, key)
        }
        if let key = first(in: annunciators, matching: { $0.hasPrefix("MINOR_") }) {
            return result(.minor, key)
        }
        return nil
    }

    private static func first(in annunciators: [String: String], matching matches: (String) -> Bool) -> String? {
        priority.first { key in
            let state = annunciators[key] ?? ""
            // Some ships report SHLD MINOR throughout normal flight; red MAJOR stays enabled by default.
            return !(key == "shld" && state.hasPrefix("MINOR_")) && matches(state)
        }
    }
}
