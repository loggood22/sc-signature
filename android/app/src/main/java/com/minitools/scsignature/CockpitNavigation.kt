package com.minitools.scsignature

internal val bodyContexts = setOf("on_foot", "eva", "dead", "downed")
private val seats = setOf("ship", "seated", "vehicle", "turret")

internal data class CockpitNavigation(
    val context: String? = null,
    val ship: String? = null,
) {
    fun telemetry(frame: Telemetry): CockpitNavigation {
        val next = frame.context
        if (next == "unknown" && context in seats && frame.isStale("vehicle") &&
            (frame.age?.get("vehicle") ?: Double.POSITIVE_INFINITY) <= 5.0) return this
        return copy(context = next, ship = if (next in seats) frame.vehicle?.className else null)
    }

    fun permits(tab: String) = tab in setOf("scanner", "ship", "body", "blueprints", "ores")

    fun fallback() = when {
        context in bodyContexts -> "body"
        else -> "ship"
    }
}

// Only a fresh edge (or an explicit tap on AUTO) calls this. Manual choices persist between edges.
internal fun routeOnModeEdge(target: String?, previous: String?, autoEnabled: Boolean): String? {
    val crossing = previous != null && (target == "body") != (previous == "body")
    return target?.takeIf { autoEnabled || crossing }
}

internal fun freshRouteEdge(previous: String?, envelope: Envelope, firstAfterHello: Boolean,
                            previousOperator: String? = null): Boolean {
    val next = envelope.tab ?: return false
    if (next !in setOf("body", "ship", "scanner") || envelope.routeEdge == false) return false
    if (next == previous && envelope.operatorMode == previousOperator) return false
    if (next == "scanner") return envelope.routeEdge == true &&
        (envelope.operatorMode == "SCANNING" || envelope.activity == "scanning")
    return envelope.routeEdge == true || !firstAfterHello
}

internal fun shipPageFor(operator: String?) = when (operator) {
    "TURRET", "MISSILE" -> "weapons"
    else -> "overview"
}
