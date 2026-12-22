package com.minitools.scsignature

/** The portable, conservative part of the SCMDB mining solver.  Unknown inputs stay unknown. */
data class MiningAnswer(val possible: Boolean?, val powerNeeded: Double?, val effectiveResistancePct: Double?)

fun miningAnswer(power: Double, resistanceFactor: Double, mass: Double?, resistancePct: Double?, decayPerMass: Double = 0.2): MiningAnswer {
    if (mass == null || resistancePct == null) return MiningAnswer(null, null, null)
    val resistance = (resistancePct / 100.0 * resistanceFactor).coerceIn(0.0, 0.95)
    val needed = mass * decayPerMass / (1.0 - resistance)
    return MiningAnswer(power >= needed, needed, resistance * 100.0)
}
