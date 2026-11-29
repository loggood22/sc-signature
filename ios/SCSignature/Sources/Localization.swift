import Foundation

/// Interface language; English is the default on every system.
/// The texts live in Localizable.xcstrings (English text = key); L() reads the selected language's
/// compiled table directly, so a change in Settings applies at once, without a restart.
/// Game terms, game data from the PC, ids and keys are never passed through L().
enum Lang {
    static let storageKey = "language"
    static var supported: [String] {
        let codes = Bundle.main.localizations.filter { $0 != "Base" && $0 != "en-GB" }
        return (["en"] + codes.filter { $0 != "en" }).reduce(into: []) { out, code in
            if !out.contains(code) { out.append(code) }
        }
    }

    static func displayName(_ code: String) -> String {
        Locale(identifier: code).localizedString(forLanguageCode: code)?.capitalized ?? code
    }

    /// The language actually shown.
    static var code: String {
        let choice = UserDefaults.standard.string(forKey: storageKey) ?? "en"
        if supported.contains(choice) { return choice }
        return "en"
    }

    private static var bundles: [String: Bundle] = [:]
    private static let lock = NSLock()

    static var bundle: Bundle { bundle(for: code) }

    static func bundle(for c: String) -> Bundle {
        lock.lock(); defer { lock.unlock() }
        if let b = bundles[c] { return b }
        let b = Bundle.main.path(forResource: c, ofType: "lproj").flatMap(Bundle.init(path:)) ?? Bundle.main
        bundles[c] = b
        return b
    }

    /// Numbers inside formats stay as the rest of the UI writes them ("0.9", never "0,9").
    static let formatLocale = Locale(identifier: "en_\u{55}\u{53}_POSIX")
}

/// The interface text for `key` (its English wording) in the selected language; English, then the key
/// itself, when the selected table does not have it.
func L(_ key: String) -> String {
    let missing = "\u{0}"
    let s = Lang.bundle.localizedString(forKey: key, value: missing, table: "Localizable")
    if s != missing { return s }
    return Lang.bundle(for: "en").localizedString(forKey: key, value: key, table: "Localizable")
}

/// A format from the catalog ("%@ target", "%ld s ago") filled with `args`.
func L(_ key: String, _ args: CVarArg...) -> String {
    String(format: L(key), locale: Lang.formatLocale, arguments: args)
}
