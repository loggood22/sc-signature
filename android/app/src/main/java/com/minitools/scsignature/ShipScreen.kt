package com.minitools.scsignature

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.res.dimensionResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.ceil
import kotlin.math.floor

/** "Ship" (and its vehicle / turret variants): every field of the telemetry stream, V3 quiet layout. */
@Composable
fun ShipScreen(state: AppState, now: Long) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val tel = state.telemetry
    if (tel == null || (tel.frames?.vehicle == null && tel.frames?.actor == null)) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            QText(stringResource(R.string.no_telemetry), sz.l, t.text, FontWeight.Bold)
            QText(
                tel?.status?.let { stringResource(R.string.pc_says, it) + (tel.source?.let { s -> " · $s" } ?: "") }
                    ?: stringResource(R.string.telemetry_howto),
                sz.m, t.dim,
            )
        }
        return
    }
    val v = tel.vehicle
    val stale = v != null && tel.isStale("vehicle")
    var view by rememberSaveable { mutableStateOf("overview") }
    AlertLine(v?.annunciators)
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        ShipViewTabs(view) { view = it }
        if (stale) Warning(stringResource(R.string.vehicle_data_old, Fmt.num(tel.age?.get("vehicle"))))
    }
    when (view) {
        "overview" -> AnimatedContent(
            targetState = v,
            transitionSpec = { fadeIn(tween(450)) togetherWith fadeOut(tween(450)) },
            contentKey = { it?.displayName ?: it?.name },
            label = "demo ship transition",
        ) { vehicle -> ShipOverview(state, vehicle) }
        "systems" -> ShipColumns({
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { PowerBus(v); Configuration(v, tel) }
        }) {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { LampStairs(v?.annunciators); Ifcs(v) }
        }
        "weapons" -> ShipColumns({ WeaponsBlock(tel.frames?.weapons) }) {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Countermeasures(tel.frames?.weapons)
                WeaponSettings(tel.frames?.weapons)
                LastScan(state, now)
            }
        }
        "records" -> {
            PilotStrip(tel.frames?.actor)
            ShipColumns({ Feedback(tel) }) { Events(tel.events) }
        }
    }
}

@Composable
private fun ShipColumns(first: @Composable () -> Unit, second: @Composable () -> Unit) {
    if (LocalSizes.current.phone) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { first(); second() }
    } else {
        Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            Box(Modifier.weight(1f)) { first() }
            Box(Modifier.weight(1f)) { second() }
        }
    }
}

@Composable
private fun ShipOverview(state: AppState, v: VehicleState?) {
    val weapons = state.telemetry?.frames?.weapons
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val gap = 12.dp
            val sideBySide = maxWidth >= 550.dp
            if (maxWidth >= 960.dp) {
                Row(horizontalArrangement = Arrangement.spacedBy(gap)) {
                    Column(Modifier.weight(.30f)) { PipConsole(state, v) }
                    Column(Modifier.weight(.44f)) { FlightReadout(v) }
                    Column(Modifier.weight(.26f), verticalArrangement = Arrangement.spacedBy(gap)) {
                        CounterReadout(weapons)
                        VehicleReadout(state, v)
                    }
                }
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(gap)) {
                    FlightReadout(v)
                    if (sideBySide) {
                        Row(horizontalArrangement = Arrangement.spacedBy(gap)) {
                            Column(Modifier.weight(1f)) { PipConsole(state, v) }
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(gap)) {
                                CounterReadout(weapons); VehicleReadout(state, v)
                            }
                        }
                    } else {
                        CounterReadout(weapons); PipConsole(state, v); VehicleReadout(state, v)
                    }
                }
            }
        }
        FlightCommandStrip(state, v)
    }
}

@Composable
private fun FlightCommandStrip(state: AppState, v: VehicleState?) {
    val t = LocalTheme.current
    val controls = state.controls
    Row(Modifier.fillMaxWidth().instrumentFrame(t).padding(horizontal = 8.dp, vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        val ready = stringResource(R.string.control_flight_ready)
        val gear = stringResource(R.string.gear)
        val status = deployment(v?.flight?.state?.gear)
        val readyButton = controls?.groups?.flatMap { it.buttons }?.firstOrNull { it.action == "v_flightready" }
        PipKey(state, readyButton, controls?.allowed == true, ready, ready, Modifier.weight(1f))
        val gearAction = cockpitAction(controls, "v_toggle_landing_system", state::send)
        val gearDown = v?.flight?.state?.gear == "DEPLOYED"
        Box(Modifier.weight(1f).heightIn(min = 48.dp)
            .background(if (gearDown) t.accent.copy(alpha = .24f) else t.hudPanelRaised)
            .drawBehind {
                if (gearDown) drawLine(t.accent, Offset(0f, size.height - 1.dp.toPx()),
                    Offset(size.width, size.height - 1.dp.toPx()), 2.dp.toPx())
            }
            .semantics { contentDescription = "$gear · $status" }
            .clickable(enabled = gearAction != null, role = androidx.compose.ui.semantics.Role.Button) { gearAction?.invoke() },
            contentAlignment = Alignment.Center) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                LandingGearIcon(v?.flight?.state?.gear)
                QText(gear, 11.sp, if (gearDown) t.accent else t.text, FontWeight.SemiBold)
            }
        }
        ConfigurationIndicator(true, "VTOL", deployment(v?.flight?.state?.vtol),
            v?.flight?.state?.vtol == "DEPLOYED", Modifier.weight(1f))
    }
}

@Composable
private fun FlightReadout(v: VehicleState?) {
    val t = LocalTheme.current
    val ins = v?.flight?.instruments
    InstrumentSection {
        val boost = ins?.boost
        Row(Modifier.fillMaxWidth().background(t.bg).padding(8.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                QText(stringResource(R.string.speed).uppercase(), 12.sp, t.dim, tracking = 1.4f)
                Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                    QText(Fmt.num(ins?.speed), 53.sp, t.text, FontWeight.SemiBold)
                    QText(stringResource(R.string.flight_speed_unit), 13.sp, t.dim, modifier = Modifier.padding(bottom = 7.dp))
                }
                HeadingTape(ins?.heading, compact = true)
            }
            val ink = if (boost?.critical == true) t.alert else t.accent
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                QText(stringResource(R.string.boost), 11.sp, t.dim)
                Canvas(Modifier.width(12.dp).height(68.dp)) {
                    drawRect(t.line)
                    boost?.reserves?.let {
                        val height = size.height * it.coerceIn(0.0, 1.0).toFloat()
                        drawRect(ink, Offset(0f, size.height - height), Size(size.width, height))
                    }
                }
                QText(Fmt.fuel(boost?.reserves), 12.sp, ink)
            }
        }
        val g = ins?.gMeter
        val gSafe = Setting.word(Setting.lookup(v?.flight?.settings, "ifcsGSafe"))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Column(Modifier.weight(1f)) {
                QText(stringResource(R.string.g_load), 12.sp, t.dim)
                QText(Fmt.num(g?.current, 1) + " g", 22.sp, t.text, FontWeight.SemiBold)
            }
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.End) {
                QText(stringResource(R.string.g_scale_max, Fmt.num(g?.max, 1)), 12.sp, t.dim)
                QText("G-safe · " + stateWord(gSafe.first), 12.sp, if (gSafe.second) t.dim else t.accent)
            }
        }
        val q = ins?.quantumFuel?.takeIf { it != 0.0 }
        ReserveLine(stringResource(R.string.h_fuel), Fmt.fuel(ins?.hydrogenFuel), Fmt.fuelFraction(ins?.hydrogenFuel))
        ReserveLine(stringResource(R.string.q_fuel), Fmt.fuel(q), Fmt.fuelFraction(q))
        v?.shieldSectors?.takeIf { it.isNotEmpty() }?.let { ShieldSectors(it) }
    }
}

/** Four faces are shown only when telemetry provides them (currently the synthetic capture tour). */
@Composable
private fun ShieldSectors(sectors: Map<String, Double>) {
    val t = LocalTheme.current
    val labels = listOf(
        "fore" to R.string.shield_fore,
        "starboard" to R.string.shield_starboard,
        "aft" to R.string.shield_aft,
        "port" to R.string.shield_port,
    )
    QText(stringResource(R.string.shield_sectors).uppercase(), 11.sp, t.dim, FontWeight.SemiBold, tracking = 1.4f)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        labels.forEach { (key, label) ->
            val value = sectors[key]
            val colour = when {
                value == null -> t.dim
                value < .55 -> t.caution
                else -> t.accent
            }
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(3.dp)) {
                QText(stringResource(label), 10.sp, t.dim, maxLines = 1)
                QSegBar(value, segments = 6, height = 5.dp, color = colour)
                QText(value?.let { "${(it * 100).toInt()}%" } ?: "—", 11.sp, colour, FontWeight.SemiBold)
            }
        }
    }
}

@Composable
private fun ReserveLine(label: String, value: String, fraction: Double?, critical: Boolean = false) {
    val t = LocalTheme.current
    val colour = if (critical) t.alert else if ((fraction ?: 1.0) < .15) t.caution else t.accent
    Row(Modifier.fillMaxWidth().heightIn(min = 26.dp), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        QText(label, 13.sp, t.dim, modifier = Modifier.weight(1.15f))
        Box(Modifier.weight(1f)) { QSegBar(fraction, segments = 12, height = 5.dp, color = colour) }
        QText(value, 14.sp, if (critical) t.alert else t.text, FontWeight.SemiBold, align = TextAlign.End,
            modifier = Modifier.widthIn(min = 52.dp))
    }
    if (critical) QText(stringResource(R.string.critical_caps), 11.sp, t.alert)
}

private data class PowerChannel(val label: Int, val system: String, val assignment: String, val toggle: String)

private val powerChannels = listOf(
    PowerChannel(R.string.control_shields, "shieldGenerators", "shields", "v_power_toggle_shields"),
    PowerChannel(R.string.pw_engines, "engines", "engine", "v_power_toggle_thrusters"),
    PowerChannel(R.string.pw_weapons, "weapons", "weapons", "v_power_toggle_weapons"),
)

@Composable
private fun PipConsole(state: AppState, v: VehicleState?) {
    val t = LocalTheme.current
    val controls = state.controls
    val buttons = controls?.groups.orEmpty().flatMap { it.buttons }.associateBy { it.action }
    val shownActions = powerChannels.flatMap { channel ->
        val prefix = "v_engineering_assignment_${channel.assignment}_"
        listOf(prefix + "decrease", prefix + "increase", channel.toggle)
    } + listOf("v_engineering_assignment_reset", "v_power_toggle")
    val allowed = controls?.allowed == true
    InstrumentSection(stringResource(R.string.control_power)) {
        val reactor = lookup(v?.power, "powerplants")
        val systemSwitch = buttons["v_power_toggle"]
        val systemPower = stringResource(R.string.system_power)
        val systemState = reactor?.let { onOff(it) } ?: "—"
        HoldToConfirmPowerButton(allowed && systemSwitch?.bound == true, stringResource(R.string.hold_power, systemPower),
            reactor == true, Modifier.fillMaxWidth().height(52.dp), "$systemPower · $systemState") {
            systemSwitch?.let { state.send(it.action) }
        }
        powerChannels.forEach { (labelRes, system, actionPart, toggle) ->
            val label = stringResource(labelRes)
            val on = lookup(v?.power, system)
            val prefix = "v_engineering_assignment_${actionPart}_"
            Row(Modifier.fillMaxWidth().drawBehind {
                drawLine(t.line.copy(alpha = .55f), Offset.Zero, Offset(size.width, 0f), 1.dp.toPx())
            }.padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                Column(Modifier.weight(1f)) {
                    QText(label, 15.sp, t.text, FontWeight.SemiBold)
                    QText(on?.let { onOff(it) } ?: "—", 11.sp, if (on == true) t.accent else t.dim)
                }
                PipKey(state, buttons[prefix + "decrease"], allowed, "−", label + " −", Modifier.width(48.dp))
                PipKey(state, buttons[prefix + "increase"], allowed, "+", label + " +", Modifier.width(48.dp))
                val button = buttons[toggle]
                HoldToConfirmPowerButton(allowed && button?.bound == true,
                    stringResource(R.string.hold_power, label), on == true) { button?.let { state.send(it.action) } }
            }
        }
        val reset = stringResource(R.string.control_power_balance)
        PipKey(state, buttons["v_engineering_assignment_reset"], allowed, reset, reset, Modifier.fillMaxWidth())
        if (controls == null) QText(stringResource(R.string.waiting_key_list), 12.sp, t.dim)
        else if (allowed && shownActions.any { buttons[it]?.bound != true }) {
            QText(stringResource(R.string.flight_unbound_hint), 12.sp, t.dim)
        }
        ControlStatus(state, shownActions)
    }
}

@Composable
private fun PipKey(state: AppState, button: ControlButton?, allowed: Boolean, label: String,
                   description: String, modifier: Modifier, status: String? = null) {
    val t = LocalTheme.current
    val enabled = allowed && button?.bound == true
    Box(modifier.heightIn(min = 48.dp).background(t.hudPanelRaised)
        .drawBehind { drawControlOutline(t, enabled, radius = 0.dp) }
        .semantics { contentDescription = description }
        .clickable(enabled = enabled, role = androidx.compose.ui.semantics.Role.Button) { button?.let { state.send(it.action) } }
        .padding(horizontal = 4.dp, vertical = 2.dp), contentAlignment = Alignment.Center) {
        val ink = if (enabled) t.text else t.dim
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            QText(label, if (label.length == 1) 24.sp else 14.sp, ink, FontWeight.SemiBold, align = TextAlign.Center)
            status?.let { QText(it, 11.sp, t.dim, align = TextAlign.Center) }
        }
    }
}

@Composable
private fun CounterReadout(w: WeaponsFrame?) {
    val t = LocalTheme.current
    InstrumentSection(stringResource(R.string.countermeasures)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            listOf("DECOY" to R.string.control_decoy, "NOISE" to R.string.control_noise).forEach { (type, label) ->
                Column(Modifier.weight(1f)) {
                    QText(stringResource(label), 13.sp, t.dim)
                    QText(w?.countermeasures?.firstOrNull { it.type == type }?.amount?.toString() ?: "—",
                        30.sp, t.text, FontWeight.SemiBold)
                }
            }
        }
    }
}

@Composable
private fun ConsolePair(label: String, value: String) {
    val t = LocalTheme.current
    Row(Modifier.fillMaxWidth().heightIn(min = 24.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically) {
        QText(label, 13.sp, t.dim, modifier = Modifier.weight(1f))
        QText(value, 13.sp, t.text, FontWeight.SemiBold, modifier = Modifier.weight(1.1f), align = TextAlign.End)
    }
}

@Composable
internal fun deployment(s: String?): String = when (s) {
        "RETRACTED" -> stringResource(R.string.gear_up)
        "DEPLOYED" -> stringResource(R.string.gear_down)
        "DEPLOYING" -> stringResource(R.string.flight_deploying)
        "RETRACTING" -> stringResource(R.string.flight_retracting)
        else -> "—"
}

internal fun cockpitAction(catalogue: ControlsCatalogue?, id: String, send: (String) -> Unit): (() -> Unit)? {
    if (catalogue?.allowed != true || catalogue.groups.none { group -> group.buttons.any { it.action == id && it.bound } }) return null
    return { send(id) }
}

@Composable
private fun LandingGearIcon(state: String?) {
    val t = LocalTheme.current
    val deployed = state == "DEPLOYED"
    val ink = if (deployed) t.accent else t.dim
    Canvas(Modifier.size(27.dp)) {
        val d = size.minDimension
        val wheelY = if (deployed) .79f else .50f
        val pen = 1.6.dp.toPx()
        fun point(x: Float, y: Float) = Offset(d * x, d * y)
        drawLine(ink, point(.13f, .23f), point(.87f, .23f), pen, StrokeCap.Round)
        for (leg in listOf(.29f, .71f)) {
            val foot = if (deployed) leg else .5f + (leg - .5f) * .5f
            drawLine(ink, point(leg, .23f), point(foot, wheelY - .07f), pen)
            if (deployed) drawCircle(ink, d * .095f, point(foot, wheelY))
            else drawCircle(ink, d * .085f, point(foot, wheelY), style = Stroke(pen))
        }
    }
}

@Composable
private fun VehicleReadout(state: AppState, v: VehicleState?) {
    InstrumentSection(stringResource(R.string.configuration)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            val lights = stringResource(R.string.lights)
            val status = v?.lightsEnabled?.let { onOff(it) } ?: "—"
            val lightsAction = cockpitAction(state.controls, "v_lights", state::send)
            ConfigurationIndicator(false, lights, status, v?.lightsEnabled == true, Modifier.weight(1f)
                .heightIn(min = 48.dp).background(LocalTheme.current.hudPanelRaised)
                .semantics { contentDescription = "$lights · $status" }
                .clickable(enabled = lightsAction != null, role = androidx.compose.ui.semantics.Role.Button) { lightsAction?.invoke() })
        }
    }
}

@Composable
private fun ConfigurationIndicator(vtol: Boolean, label: String, status: String, active: Boolean, modifier: Modifier) {
    val t = LocalTheme.current
    val ink = if (active) t.accent else t.dim
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Canvas(Modifier.size(30.dp)) {
            val d = size.minDimension
            val width = 1.6.dp.toPx()
            fun point(x: Float, y: Float) = Offset(d * x, d * y)
            fun line(x: Float, y: Float, x2: Float, y2: Float) =
                drawLine(ink, point(x, y), point(x2, y2), width, StrokeCap.Round)
            if (vtol) {
                val hull = Path().apply {
                    moveTo(d * .5f, d * .11f)
                    lineTo(d * .59f, d * .36f)
                    lineTo(d * .92f, d * .50f)
                    lineTo(d * .92f, d * .60f)
                    lineTo(d * .58f, d * .55f)
                    lineTo(d * .50f, d * .67f)
                    lineTo(d * .42f, d * .55f)
                    lineTo(d * .08f, d * .60f)
                    lineTo(d * .08f, d * .50f)
                    lineTo(d * .41f, d * .36f)
                    close()
                }
                drawPath(hull, ink, style = Stroke(width))
                for (x in listOf(.25f, .75f)) {
                    line(x, .65f, x, .9f)
                    line(x - .07f, .82f, x, .9f)
                    line(x + .07f, .82f, x, .9f)
                }
            } else {
                drawArc(ink, -90f, 180f, false, point(.20f, .19f), Size(.68f * d, .62f * d), style = Stroke(width))
                line(.54f, .19f, .54f, .81f)
                for (y in listOf(.28f, .48f, .68f)) line(.10f, y + .09f, .41f, y)
            }
        }
        QText(label, 12.sp, t.dim, align = TextAlign.Center)
        QText(status, 12.sp, ink, FontWeight.SemiBold, align = TextAlign.Center)
    }
}

@Composable
private fun ShipViewTabs(selected: String, onSelect: (String) -> Unit) {
    val t = LocalTheme.current
    val items = listOf(
        "overview" to R.string.ship_view_overview,
        "systems" to R.string.ship_view_systems,
        "weapons" to R.string.ship_view_weapons,
        "records" to R.string.ship_view_records,
    )
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        items.forEach { (id, label) ->
            val active = selected == id
            val shape = RoundedCornerShape(6.dp)
            Box(
                Modifier.background(if (active) t.hudAccent.copy(alpha = 0.16f) else t.hudPanel, shape)
                    .border(1.dp, if (active) t.hudAccent else t.hudLine, shape)
                    .clickable { onSelect(id) }
                    .padding(horizontal = 14.dp, vertical = 7.dp),
            ) {
                QText(stringResource(label).uppercase(), 12.sp, if (active) t.text else t.dim,
                    if (active) FontWeight.Bold else FontWeight.Medium, tracking = 1.5f, maxLines = 1)
            }
        }
    }
}

@Composable
fun PowerSummary(v: VehicleState?) {
    val p = v?.power
    val keys = listOf("powerplants", "engines", "weapons", "shieldGenerators")
    val on = keys.count { lookup(p, it) == true }
    val off = keys.count { lookup(p, it) == false }
    QSection(stringResource(R.string.power_bus), trailing = stringResource(R.string.power_bus_count, on, off)) {
        listOf(
            "powerplants" to R.string.pw_power_plant,
            "engines" to R.string.pw_engines,
            "weapons" to R.string.pw_weapons,
            "shieldGenerators" to R.string.pw_shield_gen,
        ).forEach { (key, label) ->
            val value = lookup(p, key)
            QRow(stringResource(label), value?.let { onOff(it) } ?: "—", off = value != true)
        }
    }
}

@Composable
fun ConfigurationSummary(v: VehicleState?) {
    val fs = v?.flight?.state
    val gear = when (fs?.gear) {
        "RETRACTED" -> stringResource(R.string.gear_up)
        "DEPLOYED" -> stringResource(R.string.gear_down)
        null -> "—"
        else -> Fmt.words(fs.gear).uppercase()
    }
    QSection(stringResource(R.string.configuration)) {
        QRow(stringResource(R.string.gear), gear, off = fs?.gear == null)
        QRow("VTOL", fs?.vtol?.let { Fmt.words(it).uppercase() } ?: "—", off = fs?.vtol == null)
        QRow(stringResource(R.string.landed), fs?.isLanded?.let { yesNo(it) } ?: "—", off = fs?.isLanded != true)
        QRow(stringResource(R.string.lights), v?.lightsEnabled?.let { onOff(it) } ?: "—", off = v?.lightsEnabled != true)
    }
}

@Composable
fun WeaponsSummary(w: WeaponsFrame?) {
    val list = w?.weapons.orEmpty()
    val ready = list.count { it.readyToFire == true }
    QSection(stringResource(R.string.weapons), trailing = stringResource(R.string.weapons_ready, ready, list.size)) {
        list.take(4).forEachIndexed { index, weapon ->
            val name = (weapon.display ?: weapon.name ?: "—").substringBefore(" · ")
            QRow("${index + 1}  $name", weapon.readyToFire?.let { yesNo(it) } ?: "—", off = weapon.readyToFire != true)
        }
        if (list.isEmpty()) QText("—", LocalSizes.current.m, LocalTheme.current.dim)
    }
}

@Composable
fun LastScanSummary(state: AppState, now: Long) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val scan = state.scan
    QSection(stringResource(R.string.last_scan)) {
        if (scan == null) QText("—", sz.m, t.dim)
        else Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            GlyphIcon(Glyph.Pin, t.text, 18.dp)
            QText(Fmt.num(scan.value.toDouble()), sz.l, if (scan.status == "unknown") t.dim else t.text,
                FontWeight.Bold, maxLines = 1)
            val what = if (scan.status == "unknown") stringResource(R.string.unknown)
                else scan.candidates.firstOrNull()?.let { "${it.name} ×${it.count}" } ?: scan.headline
            QText(what.uppercase(), sz.s, t.dim, FontWeight.SemiBold, maxLines = 1, modifier = Modifier.weight(1f))
            val ago = ((now / 1000.0) - scan.time).toLong().coerceAtLeast(0)
            QText(stringResource(R.string.seconds_ago, ago.toInt()), sz.s, t.dim, maxLines = 1)
        }
    }
}

private fun <V> lookup(d: Map<String, V>?, key: String): V? = d?.get(key) ?: d?.get(Setting.snake(key))

@Composable
private fun PowerBus(v: VehicleState?) {
    val t = LocalTheme.current
    val p = v?.power
    val items = listOf(
        "engines" to R.string.pw_engines, "weapons" to R.string.pw_weapons, "coolers" to R.string.pw_coolers, "lifeSupport" to R.string.pw_life_support,
        "gravityGenerators" to R.string.pw_gravity, "sensors" to R.string.pw_sensors, "shieldGenerators" to R.string.pw_shield_gen,
        "shieldEmitters" to R.string.pw_shield_emit,
    )
    val all = listOf("powerplants") + items.map { it.first }
    val on = all.count { lookup(p, it) == true }
    val offN = all.count { lookup(p, it) == false }
    QSection(stringResource(R.string.power_bus), trailing = if (p == null) null else stringResource(R.string.power_bus_count, on, offN)) {
        val pp = lookup(p, "powerplants")
        QRow(stringResource(R.string.pw_power_plant), pp?.let { onOff(it) } ?: "—", off = pp != true)
        Column(
            Modifier.drawBehind { drawLine(t.line, Offset(4.dp.toPx(), 0f), Offset(4.dp.toPx(), size.height - 8.dp.toPx()), 1.dp.toPx()) }
                .padding(start = 18.dp),
            verticalArrangement = Arrangement.spacedBy(7.dp),
        ) {
            items.forEach { (k, label) ->
                val b = lookup(p, k)
                QRow(stringResource(label), b?.let { onOff(it) } ?: "—", off = b != true)
            }
        }
    }
}

private val ifcsItems = listOf(
    "ifcsCoupled" to R.string.ifcs_coupled, "ifcsEsp" to R.string.ifcs_esp, "ifcsGravityCompensation" to R.string.ifcs_grav_comp,
    "ifcsGSafe" to R.string.ifcs_gsafe, "ifcsCruiseMode" to R.string.ifcs_cruise, "ifcsSpacebreakEnablesBoost" to R.string.ifcs_brake_boost,
    "ifcsSpeedLimiter" to R.string.ifcs_speed_limit, "ifcsProximityAssist" to R.string.ifcs_prox_assist,
    "ifcsProximityAssistLanding" to R.string.ifcs_prox_land, "ifcsStability" to R.string.ifcs_stability, "ifcsCore" to R.string.ifcs_core,
    "ifcsWindCompensation" to R.string.ifcs_wind_comp, "ifcsCommandBehaviour" to R.string.ifcs_cmd_behaviour,
    "ifcsGSafeDisabledByBoost" to R.string.ifcs_gsafe_boost, "advancedHudEnabledScm" to R.string.ifcs_hud_adv_scm,
    "advancedHudEnabledNav" to R.string.ifcs_hud_adv_nav, "advancedHudLabels" to R.string.ifcs_hud_labels,
    "coursePrediction" to R.string.ifcs_course_pred, "flightLightAmplification" to R.string.ifcs_light_amp,
)

@Composable
private fun Ifcs(v: VehicleState?) {
    val s = v?.flight?.settings
    QSection("IFCS · HUD") {
        SimpleGrid(ifcsItems, 2, hSpacing = 22.dp, vSpacing = 7.dp) { (k, label) ->
            val (word, off) = Setting.word(Setting.lookup(s, k))
            QRow(stringResource(label), stateWord(word), off = off, size = if (LocalSizes.current.phone) LocalSizes.current.m else 15.sp)
        }
    }
}

/** Heading tape: ticks every 5°, tens of degrees every 10°, N/E/S/W, the value in a box. */
internal fun compassDegrees(value: Double?): Double? =
    value?.takeIf { it.isFinite() }?.let { ((it % 360.0) + 360.0) % 360.0 }

internal fun compassLabel(heading: Double?): String {
    val tenths = compassDegrees(heading)?.let { Math.round(it * 10).toInt() % 3600 } ?: return "—"
    return "${tenths / 10}.${tenths % 10}°"
}

@Composable
fun HeadingTape(heading: Double?, compact: Boolean = false) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val tm = rememberTextMeasurer()
    val small = TextStyle(fontFamily = t.family, fontSize = sz.s, color = t.dim, fontFeatureSettings = "tnum")
    val big = TextStyle(fontFamily = t.family, fontSize = (sz.l.value * 0.9f).sp, color = t.text, fontWeight = FontWeight.Bold, fontFeatureSettings = "tnum")
    val h = compassDegrees(heading)
    when (LocalInstrumentLayout.current) {
        InstrumentLayout.Dense -> {
            ConsolePair(stringResource(R.string.heading), compassLabel(h))
            return
        }
        InstrumentLayout.Dials -> {
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                Canvas(Modifier.size(78.dp)) {
                    val r = size.minDimension / 2f - 3.dp.toPx()
                    drawCircle(t.hudLine, r, style = Stroke(1.dp.toPx()))
                    fun point(degrees: Double, radius: Float): Offset {
                        val angle = Math.toRadians(degrees - 90)
                        return center + Offset(kotlin.math.cos(angle).toFloat(), kotlin.math.sin(angle).toFloat()) * radius
                    }
                    for (degrees in 0 until 360 step 15) {
                        drawLine(t.dim, point(degrees.toDouble(), r - if (degrees % 90 == 0) 7.dp.toPx() else 3.dp.toPx()),
                            point(degrees.toDouble(), r), 1.dp.toPx())
                    }
                    h?.let { drawLine(t.hudAccent, point(it, r * .56f), point(it, r), 3.dp.toPx()) }
                }
                QText(compassLabel(h), 17.sp, t.text, FontWeight.SemiBold)
            }
            return
        }
        InstrumentLayout.Ribbons -> Unit
    }
    Column {
        Canvas(Modifier.fillMaxWidth().height(if (compact) 48.dp else if (sz.phone) 52.dp else 60.dp)) {
            val span = if (sz.phone) 60.0 else 100.0
            val ppd = size.width / span.toFloat()
            val base = size.height - 4.dp.toPx()
            drawLine(t.line, Offset(0f, base), Offset(size.width, base), 1.dp.toPx())
            val boxHalf = (sz.l.value * 1.9f).dp.toPx()
            if (h != null) {
                val from = floor((h - span / 2) / 5).toInt() * 5
                val to = ceil((h + span / 2) / 5).toInt() * 5
                var d = from
                while (d <= to) {
                    val x = size.width / 2 + ((d - h) * ppd).toFloat()
                    val major = d % 10 == 0
                    drawLine(t.dim, Offset(x, base), Offset(x, base - (if (major) 12 else 6).dp.toPx()), 1.5f.dp.toPx())
                    if (major && kotlin.math.abs(x - size.width / 2) > boxHalf) {
                        val deg = ((d % 360) + 360) % 360
                        val label = when (deg) { 0 -> "N"; 90 -> "E"; 180 -> "S"; 270 -> "W"; else -> "${deg / 10}" }
                        val m = tm.measure(label, small)
                        drawText(m, topLeft = Offset(x - m.size.width / 2f, base - 16.dp.toPx() - m.size.height))
                    }
                    d += 5
                }
            }
            val label = compassLabel(h)
            val m = tm.measure(label, big)
            val bw = m.size.width + 20.dp.toPx()
            val bh = m.size.height + 4.dp.toPx()
            val left = size.width / 2 - bw / 2
            drawRect(t.bg, Offset(left, 0f), Size(bw, bh))
            drawRect(if (compact) t.accent else t.text, Offset(left, 0f), Size(bw, bh), style = Stroke(1.5f.dp.toPx()))
            drawText(m, topLeft = Offset(size.width / 2 - m.size.width / 2f, 2.dp.toPx()))
        }
        if (!compact) Row {
            QLabel(stringResource(R.string.heading))
            Spacer(Modifier.weight(1f))
            QLabel(stringResource(R.string.tens_of_degrees))
        }
    }
}

@Composable
private fun Configuration(v: VehicleState?, tel: Telemetry) {
    val fs = v?.flight?.state
    QSection(stringResource(R.string.configuration)) {
        val gear = when (fs?.gear) {
            "RETRACTED" -> stringResource(R.string.gear_up); "DEPLOYED" -> stringResource(R.string.gear_down); null -> "—"
            else -> Fmt.words(fs.gear).uppercase()
        }
        QRow(stringResource(R.string.gear), gear, off = fs?.gear == null)
        QRow("VTOL", fs?.vtol?.let { Fmt.words(it).uppercase() } ?: "—", off = fs?.vtol == null)
        QRow(stringResource(R.string.landed), fs?.isLanded?.let { yesNo(it) } ?: "—", off = fs?.isLanded != true)
        QRow(stringResource(R.string.transform), fs?.transformation?.let { Fmt.words(it).uppercase() } ?: "—", off = fs?.transformation == null)
        QRow(stringResource(R.string.doors), v?.doors?.openState?.let { Fmt.words(it).uppercase() } ?: "—", off = v?.doors?.openState == null)
        QRow(stringResource(R.string.locks), v?.doors?.lockState?.let { Fmt.words(it).uppercase() } ?: "—", off = v?.doors?.lockState == null)
        QRow(stringResource(R.string.lights), v?.lightsEnabled?.let { onOff(it) } ?: "—", off = v?.lightsEnabled != true)
        if (tel.context == "turret" || tel.frames?.turret != null) {
            QRow(stringResource(R.string.turret_light_amp), tel.frames?.turret?.lightAmplification?.let { onOff(it) } ?: "—")
        }
    }
}

@Composable
private fun WeaponsBlock(w: WeaponsFrame?) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val list = w?.weapons ?: emptyList()
    val title = stringResource(R.string.weapons) + (w?.presetName?.takeIf { it.isNotEmpty() }?.let { " · $it" } ?: "") +
        (w?.presetIndex?.let { " · " + stringResource(R.string.weapons_group, it + 1) } ?: "")
    val ready = list.count { it.readyToFire == true }
    val cellW = dimensionResource(R.dimen.weapon_cell)
    QSection(title) {
        if (list.isEmpty()) QText("—", sz.m, t.dim)
        else {
            Row {
                QText(stringResource(R.string.weapons_ready, ready, list.size), sz.s, t.dim, FontWeight.SemiBold, tracking = 1.5f, modifier = Modifier.weight(1f))
                listOf(stringResource(R.string.col_pwr), stringResource(R.string.col_rdy), stringResource(R.string.col_grp)).forEach { QText(it, sz.s, t.dim, FontWeight.SemiBold, tracking = 1.5f, maxLines = 1, align = TextAlign.End, modifier = Modifier.width(cellW)) }
            }
            list.forEachIndexed { i, wp ->
                val full = wp.display ?: wp.name ?: "—"
                val name = full.substringBefore(" · ")
                val maker = if (full.contains(" · ")) full.substringAfter(" · ") else ""
                Row(verticalAlignment = Alignment.CenterVertically) {
                    QText("${i + 1}", sz.s, t.dim, modifier = Modifier.width(18.dp))
                    Row(Modifier.weight(1f)) {
                        QText(name, sz.m, t.text, FontWeight.SemiBold, maxLines = 1, modifier = Modifier.weight(1f, fill = false))
                        if (maker.isNotEmpty() && !sz.phone) QText("  $maker", sz.m, t.dim, maxLines = 1)
                    }
                    // (word, muted): muted = off / not ready / not in the group / not sent
                    val cells = listOf(
                        wp.isPowered?.let { onOff(it) to !it } ?: ("—" to true),
                        wp.readyToFire?.let { yesNo(it) to !it } ?: ("—" to true),
                        wp.containedInPreset?.let { (if (it) stringResource(R.string.in_group) else "—") to !it } ?: ("—" to true),
                    )
                    cells.forEach { (c, muted) -> QText(c, sz.m, if (muted) t.off else t.text, FontWeight.SemiBold, maxLines = 1, align = TextAlign.End, modifier = Modifier.width(cellW)) }
                }
            }
        }
    }
}

@Composable
fun Countermeasures(w: WeaponsFrame?) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val cms = w?.countermeasures ?: emptyList()
    QSection(stringResource(R.string.countermeasures)) {
        if (cms.isEmpty()) QText("—", sz.m, t.dim)
        else Row(horizontalArrangement = Arrangement.spacedBy(40.dp)) {
            cms.forEach { cm -> QBig(Fmt.words(cm.type), cm.amount?.toString() ?: "—", size = (sz.l.value * 1.3f).sp) }
        }
    }
}

@Composable
private fun WeaponSettings(w: WeaponsFrame?) {
    val s = w?.settings
    val items = listOf(
        "gimbalsLocked" to R.string.ws_gimbals, "precisionLines" to R.string.ws_prec_lines, "staggeredFire" to R.string.ws_staggered,
        "useLagPips" to R.string.ws_lag_pips, "useSinglePips" to R.string.ws_single_pips, "useFadingPips" to R.string.ws_fading_pips,
        "magnifiedUi" to R.string.ws_magnified, "fallbackConvergenceDistance" to R.string.ws_fallback_conv,
    )
    QSection(stringResource(R.string.weapon_settings)) {
        SimpleGrid(items, 2, hSpacing = 22.dp, vSpacing = 7.dp) { (k, label) ->
            val b = lookup(s, k)
            val word = when {
                b == null -> "—"
                k == "gimbalsLocked" -> stringResource(if (b) R.string.gimbals_locked else R.string.gimbals_free)
                else -> onOff(b)
            }
            QRow(stringResource(label), word, off = b != true, size = if (LocalSizes.current.phone) LocalSizes.current.m else 15.sp)
        }
    }
}

/** The last signature (pin chip) and the target's IR / EM / CS chips. */
@Composable
fun LastScan(state: AppState, now: Long) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val s = state.scan
    QSection(stringResource(R.string.last_scan), trailing = if (state.phase is Phase.Demo) stringResource(R.string.demo_values) else null) {
        if (s == null) QText("—", sz.m, t.dim)
        else {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                GlyphIcon(Glyph.Pin, t.text, 20.dp)
                QText(Fmt.num(s.value.toDouble()), (sz.l.value * 1.25f).sp, if (s.status == "unknown") t.dim else t.text, FontWeight.Bold, maxLines = 1)
                val what = if (s.status == "unknown") stringResource(R.string.unknown) else s.candidates.firstOrNull()?.let { "${it.name} ×${it.count}" } ?: s.headline
                QText((if (s.status == "near") "≈ " else "") + what.uppercase(), sz.m, t.text, FontWeight.SemiBold, maxLines = 1, modifier = Modifier.weight(1f))
                val ago = ((now / 1000.0) - s.time).toLong().coerceAtLeast(0)
                QText(stringResource(R.string.seconds_ago, ago.toInt()), sz.s, t.dim, maxLines = 1)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(24.dp)) {
                listOf("ir" to stringResource(R.string.target_ir), "em" to "EM", "cs" to "CS").forEach { (icon, label) ->
                    val chip = s.chips?.firstOrNull { it.icon == icon }
                    Column(Modifier.widthIn(min = 70.dp)) {
                        QLabel(label)
                        QText(chip?.value?.let { Fmt.num(it.toDouble()) } ?: "—", sz.m, if (chip?.value == null) t.dim else t.text, FontWeight.SemiBold)
                    }
                }
            }
        }
    }
}

@Composable
private fun Feedback(tel: Telemetry) {
    val f = tel.frames?.forceFeedback
    fun ax(a: FeedbackAxes?): String = a?.let {
        listOf("x" to it.x, "y" to it.y, "z" to it.z).joinToString("  ") { (n, v) -> "$n ${Fmt.num(v?.resistance, 2)}/${Fmt.num(v?.damping, 2)}" }
    } ?: "—"
    QSection(stringResource(R.string.force_feedback)) {
        QRow(stringResource(R.string.ffb_angular), ax(f?.angular), off = f?.angular == null)
        QRow(stringResource(R.string.ffb_linear), ax(f?.linear), off = f?.linear == null)
        QRow(stringResource(R.string.ffb_gunfire), Fmt.num(f?.gunfire, 2), off = f?.gunfire == null)
        QRow(stringResource(R.string.ffb_stick_shaker), Fmt.num(f?.stickShaker, 2), off = f?.stickShaker == null)
    }
}

@Composable
fun Events(events: List<GameEventItem>?) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    QSection(stringResource(R.string.events)) {
        if (events.isNullOrEmpty()) QText("—", sz.m, t.dim)
        events?.takeLast(5)?.reversed()?.forEach { e ->
            QRow(Fmt.words(e.type.replace("ACTOR_", "")), e.ago?.let { stringResource(R.string.seconds_ago, it.toInt()) } ?: "")
        }
    }
}

/** Thin horizontal rule (used between list rows). */
@Composable
fun Rule() {
    val t = LocalTheme.current
    Box(Modifier.fillMaxWidth().height(1.dp).background(t.line.copy(alpha = 0.6f)))
}
