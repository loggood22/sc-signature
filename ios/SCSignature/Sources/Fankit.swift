import SwiftUI
import UIKit

/// Assets from the RSI Fankit, prepared by `tools/fankit_prepare.py`
/// into the app folder `fankit` (git-ignored, supplied by the owner):
///
///     fankit/manufacturers/<theme id>.png   original light-on-dark logo files, unchanged
///     fankit/made-by-the-community.png      original "Made By The Community" logo
///     fankit/models.json + models/*.meshz   holoviewer geometry
///
/// Fankit terms: assets are shown as they are — never recoloured, tinted,
/// outlined, shadowed or distorted. Themes are built around the logos, not
/// the other way round. Missing files fall back to text.
final class Fankit {
    static let shared = Fankit()

    struct Model: Decodable, Hashable {
        let slug: String
        let name: String
        let theme: String
        let file: String
    }

    let root: URL?
    let badge: UIImage?
    let models: [Model]
    private var logos: [String: UIImage] = [:]

    private init() {
        let r = Bundle.main.url(forResource: "fankit", withExtension: nil)
        root = r
        badge = r.flatMap { UIImage(contentsOfFile: $0.appendingPathComponent("made-by-the-community.png").path) }
        if badge != nil, let r, let data = try? Data(contentsOf: r.appendingPathComponent("models.json")),
           let list = try? JSONDecoder().decode([Model].self, from: data) {
            models = list
        } else {
            models = []
        }
    }

    var isPresent: Bool { badge != nil }

    func logo(for themeID: String) -> UIImage? {
        guard badge != nil else { return nil }
        if let cached = logos[themeID] { return cached }
        guard let root else { return nil }
        let img = UIImage(contentsOfFile: root.appendingPathComponent("manufacturers/\(themeID).png").path)
        logos[themeID] = img
        return img
    }

    /// Fankit fonts are alien scripts (Banu, Xi'an) — decoration only, never for numbers or labels.
    func fontName(for themeID: String) -> String? { nil }

    func url(of model: Model) -> URL? { root?.appendingPathComponent(model.file) }

    // MARK: which hologram for which ship

    /// Keys that must all appear in the ship's name/class (letters and digits only, lower case).
    private static let modelKeys: [String: [[String]]] = [
        "aegis-sabre": [["sabre"]],
        "anvil-f7c-m-super-hornet": [["f7cm"], ["superhornet"]],
        "aopoa-khartu-al": [["khartu"]],
        "argo-mpuv-cargo": [["mpuv", "cargo"]],
        "banu-defender": [["defender"]],
        "cnou-mustang-alpha": [["mustang", "alpha"]],
        "crusader-mercury-starrunner": [["mercury"], ["starrunner"]],
        "drake-cutlass-black": [["cutlass", "black"]],
        "esperia-blade": [["blade"]],
        "kruger-p-52-merlin": [["merlin"], ["p52"]],
        "misc-freelancer-max": [["freelancer", "max"]],
        "origin-600i-explorer": [["600i"]],
        "rsi-constellation-aquila": [["constellation", "aquila"]],
        "tumbril-cyclone": [["cyclone"]],
    ]

    enum Pick: Equatable { case exact(Model), manufacturer(Model), none }

    func model(forShip name: String?, className: String?, themeID: String) -> Pick {
        let hay = ((name ?? "") + " " + (className ?? "")).lowercased().filter { $0.isLetter || $0.isNumber }
        if !hay.isEmpty {
            for m in models {
                if let alts = Self.modelKeys[m.slug], alts.contains(where: { $0.allSatisfy { hay.contains($0) } }) {
                    return .exact(m)
                }
            }
        }
        if let m = models.first(where: { $0.theme == themeID }) { return .manufacturer(m) }
        return .none
    }
}

/// Manufacturer mark: the Fankit logo as is, otherwise the name as text.
struct ManufacturerMark: View {
    @Environment(\.theme) private var t
    var height: CGFloat = 28

    var body: some View {
        if t.id != "default", let img = Fankit.shared.logo(for: t.id) {
            Image(uiImage: img).renderingMode(.original).resizable().interpolation(.high).scaledToFit().frame(height: height)
                .accessibilityLabel(t.name)
        } else {
            Text(t.label(t.id == "default" ? "SC Signature" : t.name))
                .font(t.font(height * 0.62, heading: true))
                .tracking(t.tracking)
                .foregroundStyle(t.accent)
                .lineLimit(1)
        }
    }
}

/// Community mark when the Fankit is present; otherwise a neutral non-affiliation notice.
struct CommunityBadge: View {
    @Environment(\.theme) private var t
    var height: CGFloat = 30

    var body: some View {
        if let img = Fankit.shared.badge {
            Image(uiImage: img).renderingMode(.original).resizable().interpolation(.high).scaledToFit().frame(height: height)
                .accessibilityLabel("Made By The Community")
        } else {
            Text(L("Community-made Star Citizen companion tool")).font(t.font(11)).foregroundStyle(t.dim)
        }
    }
}

enum Legal {
    /// Required next to the community logo, at least 10 pt, in a visible place.
    static let trademarks = "Star Citizen®, Roberts Space Industries® and Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC"

    /// Fankit Agreement, clause 2g (worded for an app).
    static let disclaimer = """
    This site is not endorsed by or affiliated with the Cloud Imperium or Roberts Space Industries group of companies. \
    All game content and materials are copyright Cloud Imperium Rights LLC and Cloud Imperium Rights Ltd.. \
    Star Citizen®, Squadron 42®, Roberts Space Industries®, and Cloud Imperium® are registered trademarks of \
    Cloud Imperium Rights LLC. All rights reserved.
    """

    /// (shown in the interface language; the trademark notice and the disclaimer above stay as worded by the Fankit terms)
    static var terms: String { L("Free and non-commercial: no payments, subscriptions, advertising or paid features.") }

    // Short versions of docs/PRIVACY.md, .github/SECURITY.md and DISCLAIMER.md (same words as sc_signature/legal.py),
    // in the interface language.
    static var privacy: String { L("This app collects nothing. No account, no sign-in, no analytics, no ads, no tracking. It talks only to the SC Signature client on your own PC in your local network and never to the internet. It keeps on this device only its settings and the pairing with your PC (in the Keychain). It never asks for your RSI login. The PC client reads the scanner number and the game's local telemetry; nothing of it leaves your local network.") }

    static var security: String { L("This device pairs once with the code your PC shows (2 minutes, 5 tries). After that the link is encrypted and pinned to that PC's own certificate: another machine cannot pretend to be your PC, and other devices in the network get nothing. A tap in Controls asks the PC for one key press of a fixed list of game actions; the PC refuses unless you switched control on there and Star Citizen is in front. No macros, no sequences.") }

    static var gameRules: String { L("A community-made fan tool. The PC client looks at the screen the way streaming tools do, and a tap presses one key the way a Stream Deck button does. It never reads or changes the game's memory. Whether to use it is your decision and your responsibility; it comes without any warranty.") }
}
