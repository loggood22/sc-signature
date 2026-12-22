import Foundation

/// Conservative SCMDB breakability calculation, kept in step with Python and Android vectors.
struct MiningAnswer: Equatable { let possible: Bool?; let powerNeeded: Double?; let effectiveResistancePct: Double? }

func miningAnswer(power: Double, resistanceFactor: Double, mass: Double?, resistancePct: Double?, decayPerMass: Double = 0.2) -> MiningAnswer {
    guard let mass, let resistancePct else { return MiningAnswer(possible: nil, powerNeeded: nil, effectiveResistancePct: nil) }
    let resistance = min(0.95, max(0, resistancePct / 100 * resistanceFactor))
    let needed = mass * decayPerMass / (1 - resistance)
    return MiningAnswer(possible: power >= needed, powerNeeded: needed, effectiveResistancePct: resistance * 100)
}
