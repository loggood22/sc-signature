package com.minitools.scsignature

import android.content.Context
import android.os.Handler
import android.os.Looper
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/** Which on-device presentation the debug launcher requested. */
enum class DemoPlayback { LOOP, TOUR, SHOT }

data class DemoShipProfile(
    val displayName: String,
    val manufacturer: String,
    val className: String,
    val cruiseSpeed: Double,
    val boostReserve: Double,
    val hydrogenFuel: Double,
    val quantumFuel: Double,
    val decoys: Int,
    val noise: Int,
)

/**
 * Pure, seeded generator behind the promotional tour. It deliberately knows nothing about Android time,
 * networking or user defaults, so the same seed and tick always make the same complete telemetry frame.
 */
class DemoTourGenerator(private val seed: Long = DEFAULT_SEED) {
    companion object {
        const val DEFAULT_SEED = 0x53435349474eL
        const val TICKS_PER_SHIP = 60 // DemoFeed ticks every 100 ms: about six seconds per ship.

        val ships = listOf(
            DemoShipProfile("Gatac Hyūn", "Gatac", "GAMA_Hyun", 910.0, .82, .88, .72, 12, 5),
            DemoShipProfile("Drake Cutlass Black", "Drake", "DRAK_Cutlass_Black", 720.0, .68, .76, .63, 18, 6),
            DemoShipProfile("Anvil Arrow", "Anvil", "ANVL_Arrow", 1_180.0, .91, .61, .48, 16, 4),
            DemoShipProfile("MISC Prospector", "MISC", "MISC_Prospector", 540.0, .57, .83, .79, 10, 8),
        )
    }

    fun telemetry(tick: Int): Telemetry {
        val safeTick = tick.coerceAtLeast(0)
        val shipIndex = (safeTick / TICKS_PER_SHIP) % ships.size
        return telemetry(ships[shipIndex], safeTick % TICKS_PER_SHIP, shipIndex)
    }

    fun stillTelemetry(): Telemetry = telemetry(ships[1], 31, 1)

    fun telemetry(profile: DemoShipProfile, localTick: Int, shipIndex: Int = 0): Telemetry {
        val tick = localTick.coerceIn(0, TICKS_PER_SHIP - 1)
        val seconds = tick / 10.0
        val phaseNoise = unit(shipIndex * 17 + 3)
        val lowSpeed = 22.0 + 18.0 * unit(shipIndex * 17 + 4)
        val cruise = profile.cruiseSpeed * (0.96 + phaseNoise * 0.06)
        val speed = when (tick) {
            in 0..19 -> mix(lowSpeed, cruise, smooth(tick / 19.0))
            in 20..39 -> cruise * (1.0 + 0.025 * sin((tick - 20) / 19.0 * PI))
            else -> mix(cruise, lowSpeed * .72, smooth((tick - 40) / 19.0))
        }

        val hitSector = ((seed xor (shipIndex.toLong() * 0x9E37L)).ushr(3) % 4).toInt().let { if (it < 0) it + 4 else it }
        val depth = .42 + .08 * unit(shipIndex * 17 + 8)
        val shields = linkedMapOf<String, Double>()
        listOf("fore", "starboard", "aft", "port").forEachIndexed { index, sector ->
            val hit = shieldHit(tick, depth)
            val neighbour = shieldHit(tick, .76 + .05 * unit(shipIndex * 17 + index + 20))
            val value = when {
                index == hitSector -> hit
                (index - hitSector + 4) % 4 in setOf(1, 3) -> neighbour
                else -> .97 + .015 * sin((seconds + index) * .7)
            }
            shields[sector] = value.coerceIn(.35, 1.0)
        }

        val ann = linkedMapOf(
            "pwr" to "NOMINAL", "wpn" to "NOMINAL", "thr" to "NOMINAL",
            "shld" to if (tick in 22..42) "MINOR_ON" else "NOMINAL",
            "cool" to "NOMINAL", "qdrv" to "OFF", "radr" to "NOMINAL",
            "prox" to "NOMINAL", "hit" to if (tick in 21..25) "MAJOR_ON" else "NOMINAL", "misl" to "NOMINAL",
        )
        val boostOn = tick in 13..23
        val boostDrain = if (boostOn) (tick - 13) * .018 else 0.0
        val boost = (profile.boostReserve - boostDrain + .025 * sin(seconds)).coerceIn(.24, 1.0)
        val instruments = Instruments(
            speed = speed,
            hydrogenFuel = (profile.hydrogenFuel - tick * .00012).coerceIn(0.0, 1.0),
            quantumFuel = (profile.quantumFuel - tick * .000025).coerceIn(0.0, 1.0),
            gMeter = Gauge(1.0 + 1.35 * sin(tick / 59.0 * PI), 9.0),
            boost = Boost(boostOn, if (boostOn) .88 else 0.0, boost, false),
            altitude = 1_420.0 + 90.0 * sin(seconds * .8 + shipIndex),
            radarAltitude = 335.0 + 45.0 * sin(seconds * .55 + shipIndex),
            verticalSpeedIndicator = 12.0 * cos(seconds * .8 + shipIndex),
            atmosphericDensity = .42,
            heading = (42.0 + shipIndex * 73.0 + seconds * 3.2) % 360.0,
            inSpace = false,
        )
        val settings = mapOf(
            "ifcsCoupled" to availability(true, true),
            "ifcsEsp" to availability(true, true),
            "ifcsGSafe" to availability(true, true),
            "ifcsCruiseMode" to availability(true, tick in 20..39),
            "ifcsSpeedLimiter" to availability(true, false),
            "ifcsProximityAssist" to availability(true, true),
        )
        val vehicle = VehicleState(
            name = profile.displayName,
            className = profile.className,
            manufacturer = profile.manufacturer,
            manufacturerName = profile.manufacturer,
            displayName = profile.displayName,
            type = "SPACESHIP",
            lightsEnabled = true,
            doors = Doors("CLOSED", "LOCKED"),
            annunciators = ann,
            flight = Flight(FlightState(false, "RETRACTED", "RETRACTED", null), settings, instruments),
            power = mapOf(
                "powerplants" to true, "engines" to true, "weapons" to true, "coolers" to true,
                "lifeSupport" to true, "gravityGenerators" to true, "sensors" to true,
                "shieldGenerators" to true, "shieldEmitters" to true,
            ),
            shieldSectors = shields,
        )
        val weapons = WeaponsFrame(
            presetIndex = 1,
            presetName = "Primary",
            weapons = listOf(Weapon("CF-337_Panther", "Panther repeater S3", true, true, true)),
            countermeasures = listOf(Countermeasure("DECOY", profile.decoys), Countermeasure("NOISE", profile.noise)),
        )
        val actor = ActorFrame(
            Vitals(
                health = Gauge(100.0, 100.0), oxygen = Gauge(100.0, 100.0), hunger = Gauge(68.0, 100.0),
                thirst = Gauge(57.0, 100.0), bodyTemperature = Gauge(36.8, 42.0),
                heartRate = 72.0 + 5.0 * sin(seconds * .9), gravity = 1.0, pressure = 1.0, intoxicationLevel = 0,
            ),
            ActorState("SEATED", "PILOT", "Pilot seat", "Pilot Seat", null),
            ActorEnvironment(-12.5, .02 + .006 * sin(seconds), false),
        )
        return Telemetry(
            status = "demo", source = "on-device synthetic demo", context = "ship",
            frames = Frames(VehicleFrame(vehicle), weapons, actor),
            age = mapOf("vehicle" to .05, "weapons" to .05, "actor" to .05),
            events = listOf(GameEventItem("ACTOR_ENTER_SEAT", seconds)),
        )
    }

    private fun shieldHit(tick: Int, floor: Double): Double = when {
        tick < 18 -> .98
        tick <= 24 -> mix(.98, floor, smooth((tick - 18) / 6.0))
        tick <= 51 -> mix(floor, .96, smooth((tick - 24) / 27.0))
        else -> mix(.96, .98, smooth((tick - 51) / 8.0))
    }

    private fun smooth(value: Double): Double {
        val x = value.coerceIn(0.0, 1.0)
        return x * x * (3.0 - 2.0 * x)
    }

    private fun mix(a: Double, b: Double, t: Double): Double = a + (b - a) * t

    private fun availability(enabled: Boolean, active: Boolean): JsonElement =
        JsonObject(mapOf("enabled" to JsonPrimitive(enabled), "active" to JsonPrimitive(active)))

    private fun unit(key: Int): Double {
        var z = seed + key.toLong() * -7046029254386353131L
        z = (z xor (z ushr 30)) * -4658895280553007687L
        z = (z xor (z ushr 27)) * -7723592293110705685L
        z = z xor (z ushr 31)
        return (z ushr 11).toDouble() / (1L shl 53).toDouble()
    }
}

/** Synthetic on-device data; it never reads the network, PC or captured sessions. */
class DemoFeed(
    ctx: Context,
    manufacturer: String,
    ship: String,
    private val cautionDemo: String? = null,
    private val playback: DemoPlayback = DemoPlayback.LOOP,
    seed: Long = DemoTourGenerator.DEFAULT_SEED,
) {
    var onScan: ((ScanPayload) -> Unit)? = null
    var onTelemetry: ((Telemetry) -> Unit)? = null

    private val main = Handler(Looper.getMainLooper())
    private val generator = DemoTourGenerator(seed)
    private val fixedProfile = DemoShipProfile(
        displayName = ship,
        manufacturer = manufacturer,
        className = "${manufacturer.uppercase().take(4)}_${ship.replace(" ", "_")}",
        cruiseSpeed = 720.0,
        boostReserve = .68,
        hydrogenFuel = .76,
        quantumFuel = .63,
        decoys = 18,
        noise = 6,
    )
    private var tick = 0
    private var running = false

    val controls: ControlsCatalogue? = read(ctx, "protocol/controls.json")?.let { Wire.decode(it) }?.let { env ->
        env.groups?.let { ControlsCatalogue(true, it, env.actionmaps) }
    }

    val initialScans: List<ScanPayload>
        get() = if (playback == DemoPlayback.SHOT) shotScans else sampleScans

    private fun read(ctx: Context, path: String): String? = try {
        ctx.assets.open(path).bufferedReader().use { it.readText() }
    } catch (_: Exception) {
        null
    }

    fun start() {
        running = true
        emitScan()
        onTelemetry?.invoke(frame(0))
        if (playback != DemoPlayback.SHOT) main.postDelayed(step, 100)
    }

    fun stop() {
        running = false
        main.removeCallbacks(step)
    }

    private val step: Runnable = object : Runnable {
        override fun run() {
            if (!running) return
            tick += 1
            if (tick % 40 == 0) emitScan()
            onTelemetry?.invoke(frame(tick))
            main.postDelayed(this, 100)
        }
    }

    private fun frame(i: Int): Telemetry {
        val base = when (playback) {
            DemoPlayback.TOUR -> generator.telemetry(i)
            DemoPlayback.SHOT -> generator.stillTelemetry()
            DemoPlayback.LOOP -> generator.telemetry(fixedProfile, i % DemoTourGenerator.TICKS_PER_SHIP)
        }
        val forced = cautionDemo?.lowercase()?.takeIf { it == "prox" || it == "misl" } ?: return base
        val vehicle = base.vehicle ?: return base
        val ann = vehicle.annunciators.orEmpty().mapValues { "NOMINAL" }.toMutableMap().also { it[forced] = "MAJOR_FLASHING" }
        return base.copy(frames = base.frames?.copy(vehicle = VehicleFrame(vehicle.copy(annunciators = ann))))
    }

    private fun emitScan() {
        val list = initialScans
        val index = if (playback == DemoPlayback.SHOT) 0 else (tick / 40) % list.size
        onScan?.invoke(list[index].copy(time = System.currentTimeMillis() / 1000.0))
    }

    companion object {
        private fun candidate(name: String, count: Int, base: Int, category: String = "ship", exact: Boolean = true): Candidate {
            val label = when (category) { "ship" -> "ship rock"; "ground" -> "ground / ROC"; else -> "wreck / debris" }
            return Candidate(name, count, base, category, label, exact, count * base, null,
                "$base × $count ${if (exact) "=" else "≈"} ${count * base} · $label")
        }

        private val clearGold = ScanPayload(10755, "exact", "Gold ×3", listOf(candidate("Gold", 3, 3585)))
        private val honestChoice = ScanPayload(
            6800, "exact", "Lindinium ×2 · or Wreck debris S ×4",
            listOf(candidate("Lindinium", 2, 3400), candidate("Wreck debris S", 4, 1700, "debris")),
        )
        val shotScans = listOf(clearGold, honestChoice)
        val sampleScans = listOf(
            clearGold,
            honestChoice,
            ScanPayload(8570, "exact", "Aluminium ×2", listOf(candidate("Aluminium", 2, 4285))),
            ScanPayload(12000, "exact", "ROC deposit ×3", listOf(candidate("ROC deposit", 3, 4000, "ground"), candidate("Hand deposit", 4, 3000, "ground"))),
            ScanPayload(6340, "exact", "Quantainium ×2", listOf(candidate("Quantainium", 2, 3170))),
            ScanPayload(8000, "exact", "ROC deposit ×2", listOf(candidate("ROC deposit", 2, 4000, "ground"), candidate("Wreck panel", 4, 2000, "debris"))),
            ScanPayload(12345, "unknown", "unknown signature 12345", emptyList()),
        )
    }
}
