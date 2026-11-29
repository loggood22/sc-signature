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

    fun permits(tab: String) = tab in setOf("scanner", "ship", "body")

    fun fallback() = when {
        context in bodyContexts -> "body"
        else -> "ship"
    }

    fun route(target: String?, fresh: Boolean): String? = when {
        target == null -> null
        context in bodyContexts -> "body"
        target == "scanner" && (context == "turret" || !fresh) -> fallback()
        !permits(target) -> fallback()
        else -> target
    }
}

/**
 * The person's choice of tab outranks AUTO:
 *  - a scan or the scanner mode never moves the tab (SCAN keeps its own list; only ship modes move it);
 *  - a tab chosen by hand holds until the next route edge or a tap on AUTO;
 *  - leaving the seat or sitting down always switches between BODY and SHIP and ends the hold.
 * [hold] = the PC's mode (its `tab`) when the person last chose a tab by hand; null = no hold.
 */
internal data class RouteDecision(val tab: String?, val hold: String?)

internal const val NO_HOLD = "\u0000none"

internal fun routeOnModeEdge(target: String?, previous: String?, hold: String?, autoEnabled: Boolean): RouteDecision = when {
    target != null && previous != null && (target == "body") != (previous == "body") ->
        RouteDecision(if (target == "scanner") "ship" else target, null)      // on foot <-> in a seat: always
    !autoEnabled || target == null -> RouteDecision(null, hold)
    target == "scanner" -> RouteDecision(null, hold)
    hold != null && target == hold -> RouteDecision(null, hold)      // the same mode came back: the choice stays
    else -> RouteDecision(target, null)
}

internal fun freshRouteEdge(previous: String?, envelope: Envelope, firstAfterHello: Boolean): Boolean {
    val next = envelope.tab ?: return false
    if (next == previous || envelope.routeEdge == false) return false
    // Older PCs replay an unmarked initial mode. A scanner transition requires a fresh,
    // positively identified SCN edge from the PC that distinguishes the live scanner view from scan history.
    if (next == "scanner") return envelope.routeEdge == true && envelope.activity == "scanning"
    return envelope.routeEdge == true || !firstAfterHello
}
