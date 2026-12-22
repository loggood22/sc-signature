@file:OptIn(ExperimentalSerializationApi::class)

package com.minitools.scsignature

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNamingStrategy
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.jsonPrimitive

// Messages of docs/PROTOCOL.md. Keys arrive in snake_case. Every field is optional: the PC sends only
// what it read the same in 2 of 3 frames, and older/newer PCs may differ. Missing = "—" on screen.

object Wire {
    val json = Json {
        ignoreUnknownKeys = true
        explicitNulls = false
        coerceInputValues = true
        isLenient = true
        namingStrategy = JsonNamingStrategy.SnakeCase
        encodeDefaults = true
    }

    fun decode(text: String): Envelope = json.decodeFromString(Envelope.serializer(), text)
}

// ---------------------------------------------------------------- envelope

@Serializable
data class Envelope(
    val type: String = "",
    val server: String? = null,
    val v: Int? = null,
    val time: Double? = null,
    /** object in "telemetry", status word in "status" */
    val telemetry: JsonElement? = null,
    val scan: ScanPayload? = null,
    val history: List<ScanPayload>? = null,
    val allowed: Boolean? = null,
    val groups: List<ControlGroup>? = null,
    val actionmaps: String? = null,
    val id: Int? = null,
    val action: String? = null,
    val ok: Boolean? = null,
    val reason: String? = null,
    val error: String? = null,
    // login (docs/PROTOCOL.md "Connection")
    val nonce: String? = null,
    val pairing: Boolean? = null,
    val device: String? = null,
    val token: String? = null,
    val proof: String? = null,
    /** "mode": the screen the PC decided to show (scanner/ship/body) */
    val tab: String? = null,
    val shipClass: String? = null,
    val routeEdge: Boolean? = null,
    val activity: String? = null,
    @SerialName("operator") val operatorMode: String? = null,
    /** `channels`: choices discovered on the PC and the channel it actually applied. */
    val available: List<ChannelInfo>? = null,
    val active: ChannelInfo? = null,
) {
    fun telemetryFrame(): Telemetry? =
        (telemetry as? JsonObject)?.let { Wire.json.decodeFromJsonElement(Telemetry.serializer(), it) }

}

// ---------------------------------------------------------------- scan

@Serializable
data class Candidate(
    val name: String = "",
    val count: Int = 0,
    val base: Int = 0,
    val category: String = "",
    val categoryLabel: String? = null,
    val exact: Boolean = false,
    val expected: Int? = null,
    val note: String? = null,
    val detail: String? = null,
)

/** For a number the table cannot decode: the closest group sums (shown under "Unknown signature", not a decoding). */
@Serializable
data class Nearest(
    val name: String = "",
    val count: Int = 0,
    val expected: Int = 0,
    val diff: Int = 0,
    val categoryLabel: String? = null,
)

@Serializable
data class ChipInfo(val icon: String = "?", val label: String? = null, val value: Int? = null)

@Serializable
data class ScanPayload(
    val value: Int = 0,
    val status: String = "unknown",
    val headline: String = "",
    val candidates: List<Candidate> = emptyList(),
    val more: Int? = null,
    val time: Double = 0.0,
    val readHow: String? = null,
    val chips: List<ChipInfo>? = null,
    val nearest: List<Nearest>? = null,
)

// ---------------------------------------------------------------- telemetry

@Serializable
data class Gauge(val current: Double? = null, val max: Double? = null) {
    val fraction: Double?
        get() {
            val c = current ?: return null
            val m = max ?: return null
            if (m <= 0) return null
            return (c / m).coerceIn(0.0, 1.0)
        }
}

@Serializable
data class Boost(val engaged: Boolean? = null, val output: Double? = null, val reserves: Double? = null, val critical: Boolean? = null)

@Serializable
data class Instruments(
    val speed: Double? = null,
    val hydrogenFuel: Double? = null,
    val quantumFuel: Double? = null,
    val gMeter: Gauge? = null,
    val boost: Boost? = null,
    val altitude: Double? = null,
    val radarAltitude: Double? = null,
    val verticalSpeedIndicator: Double? = null,
    val atmosphericDensity: Double? = null,
    val heading: Double? = null,
    val inSpace: Boolean? = null,
)

@Serializable
data class FlightState(val isLanded: Boolean? = null, val gear: String? = null, val vtol: String? = null, val transformation: String? = null)

/** Flight settings mix {enabled, active} objects and plain bools: kept raw and read with [Setting]. */
@Serializable
data class Flight(
    val state: FlightState? = null,
    val settings: Map<String, JsonElement>? = null,
    val instruments: Instruments? = null,
)

@Serializable
data class Doors(val openState: String? = null, val lockState: String? = null)

@Serializable
data class VehicleState(
    val name: String? = null,
    val className: String? = null,
    val manufacturer: String? = null,
    val displayName: String? = null,
    val manufacturerCode: String? = null,
    val manufacturerName: String? = null,
    val theme: String? = null,
    val type: String? = null,
    val lightsEnabled: Boolean? = null,
    val doors: Doors? = null,
    val annunciators: Map<String, String>? = null,
    val flight: Flight? = null,
    val power: Map<String, Boolean>? = null,
    /** Legacy per-face charge (0...1). LIVE 5.0 supplies shields.faces. */
    val shieldSectors: Map<String, Double>? = null,
    val shields: Shields? = null,
    val health: Double? = null,
    val masterMode: MasterMode? = null,
    val quantumTravel: QuantumTravel? = null,
)

@Serializable data class Shields(val level: Double? = null, val faces: List<Double>? = null)
@Serializable data class MasterMode(val mode: String? = null, val spooled: Boolean? = null)
@Serializable data class LocationName(val id: String? = null, val displayName: String? = null)
@Serializable data class QuantumTravel(val state: String? = null, val spoolRatio: Double? = null,
    val calibrationRatio: Double? = null, val destination: LocationName? = null, val etaSeconds: Double? = null,
    val remainingDistanceM: Double? = null)

@Serializable
data class VehicleFrame(val state: VehicleState? = null)

@Serializable
data class Weapon(
    val name: String? = null,
    val display: String? = null,
    val isPowered: Boolean? = null,
    val readyToFire: Boolean? = null,
    val containedInPreset: Boolean? = null,
)

@Serializable
data class Countermeasure(val type: String? = null, val amount: Int? = null)

@Serializable
data class WeaponsFrame(
    val settings: Map<String, Boolean>? = null,
    val presetIndex: Int? = null,
    val presetName: String? = null,
    val weapons: List<Weapon>? = null,
    val countermeasures: List<Countermeasure>? = null,
)

@Serializable
data class Vitals(
    val health: Gauge? = null,
    val oxygen: Gauge? = null,
    val hunger: Gauge? = null,
    val thirst: Gauge? = null,
    val bodyTemperature: Gauge? = null,
    val heartRate: Double? = null,
    val gravity: Double? = null,
    val pressure: Double? = null,
    val intoxicationLevel: Int? = null,
)

@Serializable
data class ActorState(
    val locomotion: String? = null,
    val crewRole: String? = null,
    val seatName: String? = null,
    val seatDisplay: String? = null,
    val uecBalance: Long? = null,
    val operatorMode: String? = null, val location: ActorLocation? = null,
    val trackedContract: ActorContract? = null, val crimeStat: Int? = null, val playerName: String? = null,
    val missions: List<ContractDetails>? = null
)
@Serializable data class ActorLocation(val hierarchy: List<LocationName>? = null, val jurisdiction: LocationName? = null,
    val armisticeZone: Boolean? = null,
    val logArmistice: Boolean? = null,
    val monitored: Boolean? = null,
    val privateProperty: Boolean? = null
)
@Serializable data class ContractObjective(val text: String? = null)
@Serializable data class ContractDetails(val title: String? = null, val giverName: String? = null,
    val currentObjective: ContractObjective? = null, val objectivesCompleted: Int? = null,
    val objectivesTotal: Int? = null, val endsAtUnixMs: Long? = null,
    val contractId: String? = null,
    val status: String? = null,
    val revision: Long? = null,
    val reputation: String? = null,
    val result: String? = null,
    val objectiveState: String? = null,
    val reward: String? = null,
    val systems: List<String>? = null,
    val missionType: String? = null,
    val blueprints: List<MissionBlueprint>? = null
)
@Serializable data class ActorContract(val details: ContractDetails? = null,
    val revision: Long? = null
)

@Serializable
data class ActorEnvironment(
    val externalTemperature: Double? = null,
    val ambientRadiationRate: Double? = null,
    val breathableAtmosphere: Boolean? = null,
)

@Serializable
data class ActorFrame(val vitals: Vitals? = null, val state: ActorState? = null, val environment: ActorEnvironment? = null)

@Serializable
data class AxisFeedback(val resistance: Double? = null, val damping: Double? = null)

@Serializable
data class FeedbackAxes(val x: AxisFeedback? = null, val y: AxisFeedback? = null, val z: AxisFeedback? = null)

@Serializable
data class ForceFeedbackFrame(
    val angular: FeedbackAxes? = null,
    val linear: FeedbackAxes? = null,
    val gunfire: Double? = null,
    val stickShaker: Double? = null,
)

@Serializable
data class TurretFrame(val lightAmplification: Boolean? = null)

@Serializable
data class Frames(
    val vehicle: VehicleFrame? = null,
    val weapons: WeaponsFrame? = null,
    val actor: ActorFrame? = null,
    val forceFeedback: ForceFeedbackFrame? = null,
    val turret: TurretFrame? = null,
    val game: GameFrame? = null,
    val header: FrameHeader? = null,
    val logQuantum: LogQuantum? = null,
    val activity: List<ActivityItem>? = null,
    val transformKnown: Boolean? = null
)

@Serializable data class FrameHeader(
    val gameTimeUnixMs: Long? = null
)
@Serializable data class ActivityItem(
    val time: String? = null,
    val kind: String? = null,
    val detail: String? = null
)
@Serializable data class LogQuantum(
    val target: String? = null,
    val fuelRequested: Boolean? = null,
    val phase: String? = null
)
@Serializable data class MissionBlueprint(
    val id: String? = null,
    val name: String? = null
)
@Serializable data class VideoMemory(
    val usedMb: Long? = null,
    val budgetMb: Long? = null
)
@Serializable data class ServerPerformance(
    val fps: Double? = null,
    val minFrameTimeMs: Double? = null,
    val maxFrameTimeMs: Double? = null,
    val hitchCount: Long? = null
)

@Serializable data class GameNetwork(val pingMs: Double? = null, val packetLossPercent: Double? = null,
    val bitsPerSecondIn: Long? = null,
    val bitsPerSecondOut: Long? = null
)
@Serializable data class GameDebug(val fps: Double? = null, val network: GameNetwork? = null, val shardName: String? = null,
    val frameTimeMs: Double? = null,
    val mainThreadMs: Double? = null,
    val renderThreadMs: Double? = null,
    val gpuMs: Double? = null,
    val vram: VideoMemory? = null,
    val server: ServerPerformance? = null,
    val universeTimeUnixMs: Long? = null
)
@Serializable data class GameFrame(val state: String? = null, val menuOpen: Boolean? = null,
    val gameMode: String? = null, val debug: GameDebug? = null,
    val logShard: String? = null
) {
    val phase: String? get() = when {
        menuOpen == true || state == "FRONT_END" -> "MENU"
        state == "LOADING" || state == "IN_GAME" -> state
        else -> null
    }
}

internal val QuantumTravel.phase: String? get() =
    if (state == "IDLE" && spoolRatio != null && spoolRatio > 0 && spoolRatio < 1) "SPOOLING" else state

@Serializable
data class GameEventItem(val type: String = "", val ago: Double? = null)

@Serializable
data class Telemetry(
    val status: String? = null,
    val source: String? = null,
    /** PC-decided: on_foot | eva | ship | vehicle | turret | seated | downed | dead | unknown */
    val context: String? = null,
    val frames: Frames? = null,
    val age: Map<String, Double>? = null,
    val events: List<GameEventItem>? = null,
    val channel: ChannelInfo? = null,
) {
    fun gameTime(now: Long, received: Long): Long {
        val game = frames?.header?.gameTimeUnixMs?.takeIf { it > 0 } ?: return now
        return game + ((age?.get("header") ?: 0.0) * 1000).toLong() + (now - received).coerceAtLeast(0)
    }
    val vehicle: VehicleState? get() = frames?.vehicle?.state
    fun isStale(frame: String, after: Double = 3.0): Boolean = (age?.get(frame) ?: Double.POSITIVE_INFINITY) > after
}
@Serializable data class ChannelInfo(val channel: String? = null, val version: String? = null)

fun ChannelInfo.shortLabel(): String {
    val name = if (channel == "auto") "AUTO" else channel?.ifEmpty { null } ?: "AUTO"
    val majorMinor = version?.split(".")?.take(2)?.joinToString(".")
    return listOfNotNull(name, majorMinor).joinToString(" ")
}

/** One flight setting: a plain flag (ON/OFF) or {enabled, active} (ACT / ARM / OFF). Missing = "—". */
object Setting {
    fun lookup(map: Map<String, JsonElement>?, camel: String): JsonElement? {
        if (map == null) return null
        return map[camel] ?: map[snake(camel)]
    }

    fun snake(camel: String): String = buildString {
        camel.forEach { ch -> if (ch.isUpperCase()) { append('_'); append(ch.lowercaseChar()) } else append(ch) }
    }

    /** word + "off" (muted) flag */
    fun word(e: JsonElement?): Pair<String, Boolean> {
        when (e) {
            null -> return "—" to true
            is JsonPrimitive -> {
                val b = e.booleanOrNull ?: return "—" to true
                return (if (b) "ON" else "OFF") to !b
            }
            is JsonObject -> {
                val enabled = e["enabled"]?.jsonPrimitive?.booleanOrNull
                val active = e["active"]?.jsonPrimitive?.booleanOrNull
                if (enabled == true && active == true) return "ACT" to false
                if (enabled == true) return "ARM" to false
                return "OFF" to true
            }
            else -> return "—" to true
        }
    }

    fun isOn(e: JsonElement?): Boolean? = when (e) {
        is JsonPrimitive -> e.booleanOrNull
        is JsonObject -> (e["enabled"]?.jsonPrimitive?.booleanOrNull == true) && (e["active"]?.jsonPrimitive?.booleanOrNull == true)
        else -> null
    }
}

// ---------------------------------------------------------------- controls

@Serializable
data class ControlButton(
    val action: String = "",
    val label: String = "",
    val binding: String = "",
    val bound: Boolean = false,
    val source: String = "",
    val hint: String? = null,
    val holdable: Boolean? = null
)

@Serializable
data class ControlGroup(val name: String = "", val buttons: List<ControlButton> = emptyList())

data class ControlsCatalogue(val allowed: Boolean, val groups: List<ControlGroup>, val actionmaps: String?)

data class CommandResult(val action: String, val ok: Boolean, val reason: String, val timeMs: Long)

/** A refused command the person can do something about; the rest (too fast, busy, ...) stays silent. */
internal enum class CommandNotice { CONTROL_OFF, GAME_NOT_IN_FRONT, NO_KEY, MOUSE_BINDING, UNSUPPORTED, WRONG_MODE,
    RATE_LIMITED, FILTERED, MAP_INACTIVE, HOLD_NOT_ALLOWED, UNKNOWN_ACTION, FAILED, UNAUTHENTICATED,
    TRIGGER_ACTIONS_OFF }

/**
 * Owner 25.11: a button just does its job — no "sent", no disclaimers. Only a refusal that needs the person is
 * shown, in the interface language (the PC's reason is English text: matched here, never shown as is).
 */
internal fun commandNotice(ok: Boolean, reason: String?): CommandNotice? {
    if (ok) return null
    val r = reason.orEmpty()
    CommandNotice.entries.firstOrNull { it.name == r }?.let { return it }
    return when {
        r.startsWith("control from") -> CommandNotice.CONTROL_OFF
        r.startsWith("Star Citizen is not the active window") -> CommandNotice.GAME_NOT_IN_FRONT
        r.startsWith("no key bound") -> CommandNotice.NO_KEY
        r.startsWith("bound to the mouse") -> CommandNotice.MOUSE_BINDING
        r.startsWith("binding not supported") -> CommandNotice.UNSUPPORTED
        r.startsWith("the game screen does not show") -> CommandNotice.WRONG_MODE
        else -> null                     // busy / too fast / not on the list: nothing to do about it
    }
}

// ---------------------------------------------------------------- outgoing

object Outgoing {
    /**
     * Login with the token of an earlier pairing (only ever sent to the pinned certificate). [listener] = this
     * device's listener certificate, so the PC can recognise it on the PC -> device fallback.
     */
    fun login(device: String, token: String, listener: String? = null): String = Wire.json.encodeToString(JsonObject.serializer(),
        JsonObject(buildMap {
            put("type", JsonPrimitive("hello")); put("device", JsonPrimitive(device)); put("token", JsonPrimitive(token))
            put("v", JsonPrimitive(4))
            if (listener != null) put("listener", JsonPrimitive(listener))
        }))

    fun pair(nonce: String, name: String, proof: String, listener: String? = null): String = Wire.json.encodeToString(JsonObject.serializer(),
        JsonObject(buildMap {
            put("type", JsonPrimitive("pair")); put("nonce", JsonPrimitive(nonce)); put("name", JsonPrimitive(name))
            put("proof", JsonPrimitive(proof))
            put("v", JsonPrimitive(4))
            if (listener != null) put("listener", JsonPrimitive(listener))
        }))

    fun command(action: String, id: Int, holdMs: Long = 0): String = Wire.json.encodeToString(JsonObject.serializer(),
        JsonObject(buildMap {
            put("type", JsonPrimitive("command"))
            put("action", JsonPrimitive(action))
            put("id", JsonPrimitive(id))
            if (holdMs > 0) put("hold_ms", JsonPrimitive(holdMs))
        }))

    fun setChannel(channel: String): String = Wire.json.encodeToString(JsonObject.serializer(),
        JsonObject(mapOf("type" to JsonPrimitive("set_channel"), "channel" to JsonPrimitive(channel))))

}

// ---------------------------------------------------------------- formatting

object Fmt {
    /** thin-space thousands, fixed digits; null / non-finite = "—" */
    fun num(v: Double?, digits: Int = 0): String {
        if (v == null || !v.isFinite()) return "—"
        val s = String.format(java.util.Locale.ENGLISH, "%,.${digits}f", v)
        return s.replace(",", " ")
    }

    fun int(v: Long?): String = if (v == null) "—" else num(v.toDouble())

    /** Gauges with max 1 are fractions (oxygen in LIVE 4.10): shown as percent. */
    fun gauge(g: Gauge?): String {
        val c = g?.current ?: return "—"
        val m = g.max
        if (m != null && kotlin.math.abs(m - 1) < 0.0001) return "${Math.round(c * 100)} %"
        return num(c)
    }

    /** Fuel: values in 0…1 are shown as percent. */
    fun fuel(v: Double?): String {
        if (v == null || !v.isFinite()) return "—"
        return if (v <= 1.0001) "${Math.round(v * 100)} %" else num(v, 1)
    }

    fun fuelFraction(v: Double?): Double? {
        if (v == null || !v.isFinite() || v > 1.0001) return null
        return v.coerceIn(0.0, 1.0)
    }

    fun words(s: String?): String {
        if (s.isNullOrEmpty()) return "—"
        return s.replace('_', ' ').lowercase().split(' ').joinToString(" ") { w -> w.replaceFirstChar { it.uppercaseChar() } }
    }

    fun pct(v: Double?, digits: Int = 0): String = if (v == null || !v.isFinite()) "—" else "${num(v, digits)} %"

    fun signedPct(v: Double?): String {
        if (v == null || !v.isFinite()) return "—"
        val r = Math.round(v)
        return (if (r > 0) "+" else if (r < 0) "−" else "") + "${kotlin.math.abs(r)} %"
    }

    fun clock(epochSeconds: Double): String {
        val f = java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.ENGLISH)
        return f.format(java.util.Date((epochSeconds * 1000).toLong()))
    }
}

internal val durationActions = setOf("foip_viewownplayer", "v_scanning_trigger_scan", "v_ifcs_speed_limiter_down", "v_ifcs_speed_limiter_up")
