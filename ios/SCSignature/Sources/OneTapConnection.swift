import Foundation

enum OneTapStage: Equatable { case inactive, searching, comparing, connected }

/// Pure launch/reconnect model: first use has one PC approval, remembered PCs have no actions.
struct OneTapConnection: Equatable {
    var stage: OneTapStage = .inactive
    var comparisonCode: String?

    func launched() -> Self { .init(stage: .searching) }
    func listenerReady() -> Self { stage == .connected ? self : .init(stage: .searching) }
    func comparing(_ code: String) -> Self { .init(stage: .comparing, comparisonCode: code) }
    func connected() -> Self { .init(stage: .connected) }
    func stopped() -> Self { .init() }
    func userActions(firstPairing: Bool) -> Int { firstPairing ? 1 : 0 }
}

func displayComparisonCode(_ code: String?) -> String {
    guard let code, code.count == 6, code.allSatisfy(\.isNumber) else { return "— — —   — — —" }
    return "\(code.prefix(3)) \(code.suffix(3))"
}
