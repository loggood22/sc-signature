package com.minitools.scsignature

import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics

import android.content.res.Configuration
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.size
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.animation.Crossfade
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// ------------------------------------------------------------------------------------------- Scanner

/**
 * SCANNER: the signature, every exact integer fit, and recent readings.
 */
@Composable
fun ScannerScreen(state: AppState, now: Long, onMiningReference: (String) -> Unit) {
    val live: @Composable () -> Unit = {
        InstrumentSection(stringResource(R.string.tab_scanner)) {
            ScanCard(state.scan, now, onMiningReference)
            ActionGrid(state, ids = listOf("v_dec_scan_focus_level", "v_inc_scan_focus_level", "v_scanning_trigger_scan"))
        }
    }
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        if (maxWidth >= 760.dp) {
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                Column(Modifier.weight(2f), verticalArrangement = Arrangement.spacedBy(12.dp)) { live() }
                Column(Modifier.weight(1f)) { ScanStrip(state) }
            }
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { live(); ScanStrip(state) }
        }
    }
}

@Composable
private fun mainName(s: ScanPayload): String {
    val c = s.candidates.firstOrNull() ?: return stringResource(R.string.unknown_signature)
    return (if (c.exact) "" else "≈ ") + "${c.name} ×${c.count}"
}

@Composable
fun ScanCard(s: ScanPayload?, now: Long, onMiningReference: (String) -> Unit = {}) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val phone = sz.phone
    if (s == null) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
            QText(stringResource(R.string.no_signature), if (phone) 34.sp else 52.sp, t.dim, FontWeight.Bold, maxLines = 1)
            QText(stringResource(R.string.no_signature_hint), sz.m, t.dim, align = TextAlign.Center, maxLines = 3)
        }
        return
    }
    val top = s.candidates.firstOrNull()
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(if (phone) 8.dp else 12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            GlyphIcon(Glyph.Pin, t.dim, 15.dp)
            QText(stringResource(R.string.signature_caps), sz.s, t.dim, FontWeight.SemiBold, tracking = 3f, maxLines = 1)
            val ago = (now / 1000.0 - s.time).toLong().coerceAtLeast(0)
            QText("· " + if (ago < 3600) stringResource(R.string.seconds_ago, ago.toInt()) else Fmt.clock(s.time), sz.s, t.dim, maxLines = 1)
        }
        QText(Fmt.num(s.value.toDouble()), if (phone) 64.sp else 96.sp, t.text, FontWeight.Bold, maxLines = 1)
        QText(mainName(s).uppercase(), if (phone) 30.sp else 52.sp, if (s.status == "unknown") t.dim else t.text, FontWeight.Bold,
            tracking = 2f, maxLines = 2, align = TextAlign.Center)
        top?.detail?.takeIf { it.isNotEmpty() }?.let { QText(it, sz.m, t.dim, maxLines = 2, align = TextAlign.Center) }
        if (top != null) QText(stringResource(R.string.bp_scan_link), sz.s, t.accent, FontWeight.Bold,
            modifier = Modifier.clickable { onMiningReference(top.name) }.padding(vertical = 6.dp))
        s.candidates.drop(1).filter { it.name != top?.name }.take(3).forEach {
            QText(stringResource(R.string.or_candidate, "${it.name} ×${it.count} · ${scanCategoryLabel(it.category, it.categoryLabel)}"), sz.m, t.dim, maxLines = 2, align = TextAlign.Center)
        }
        if (s.status == "near") Warning(stringResource(R.string.warn_approximate))
        if (s.readHow == "repaired") Warning(stringResource(R.string.warn_repaired))
        // not in the table: the closest sums, as plain facts - the card above still says "Unknown signature"
        val near = s.nearest.orEmpty()
        if (s.status == "unknown" && near.isNotEmpty()) {
            QText(stringResource(R.string.nearest_caps), sz.s, t.dim, FontWeight.SemiBold, tracking = 3f, maxLines = 1)
            near.forEach {
                val d = (if (it.diff > 0) "+" else "−") + Fmt.num(kotlin.math.abs(it.diff).toDouble())
                QText(stringResource(R.string.nearest_row, "${it.name} ×${it.count}", Fmt.num(it.expected.toDouble()), d,
                    it.categoryLabel.orEmpty()), sz.m, t.dim, maxLines = 2, align = TextAlign.Center)
            }
        }
    }
}

internal fun scanCategoryLabel(category: String, label: String?): String =
    label?.takeIf { it.isNotBlank() } ?: category


/** Narrow strip: the signatures before the current one, newest first. */
@Composable
private fun ScanStrip(state: AppState) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val items = state.history.drop(1).take(8)
    QSection(stringResource(R.string.last_signatures), trailing = if (state.phase is Phase.Demo) stringResource(R.string.demo_short) else null) {
        if (items.isEmpty()) QText("—", sz.m, t.dim)
        items.forEach { h ->
            Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(vertical = 3.dp)) {
                QText(Fmt.num(h.value.toDouble()), (sz.m.value + 3).sp, if (h.status == "unknown") t.dim else t.text, FontWeight.SemiBold, maxLines = 1)
                val decoded = h.candidates.take(2).joinToString(" · ${stringResource(R.string.or_short)} ") { "${it.name} ×${it.count}" }
                QText(if (h.status == "unknown") stringResource(R.string.unknown) else decoded.ifEmpty { h.headline },
                    sz.s, t.dim, maxLines = 1, modifier = Modifier.weight(1f))
                QText(Fmt.clock(h.time), sz.s, t.dim, maxLines = 1)
            }
        }
    }
}

@Composable
fun Warning(text: String) {
    val t = LocalTheme.current
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        GlyphIcon(Glyph.Triangle, t.caution, 18.dp)
        QText(text, LocalSizes.current.m, t.caution, FontWeight.SemiBold)
    }
}


// ------------------------------------------------------------------------------------------- Body

/** On foot / EVA / downed / dead: the body, large. */
@Composable
fun BodyScreen(state: AppState, now: Long) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val tel = state.telemetry
    val ctx = tel?.context ?: "unknown"
    if (ctx == "dead" || ctx == "downed") {
        Row(
            Modifier.fillMaxWidth().background(t.alert).drawBehind { drawRect(t.text, style = Stroke(3.dp.toPx())) }.padding(18.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            GlyphIcon(Glyph.Octagon, t.bg, 40.dp, holeColor = t.alert)
            Column {
                QText(stringResource(if (ctx == "dead") R.string.you_died else R.string.downed_waiting), sz.l, t.bg, FontWeight.Bold)
                QText(stringResource(if (ctx == "dead") R.string.you_died_hint else R.string.downed_hint), sz.m, t.bg)
            }
        }
    }
    if (state.liveShot == "activity") ActivityPanel(state)
    if (state.liveShot == "mission") MissionPanels(state, now)
    val role = when (ctx) {
        "eva" -> R.string.body_eva; "on_foot" -> R.string.body_on_foot; "dead" -> R.string.body_dead
        "downed" -> R.string.body_downed
        "seated" -> if (tel?.frames?.actor?.state?.crewRole == "PILOT") R.string.pilot else null
        else -> null
    }
    val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
    BoxWithConstraints(Modifier.fillMaxWidth(), contentAlignment = Alignment.TopEnd) {
        if (landscape && maxWidth >= 680.dp) {
            Row(Modifier.widthIn(max = 1100.dp).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(22.dp)) {
                Column(Modifier.weight(1.65f)) { BodyStatusPanels(state, role, now) }
                Column(Modifier.weight(1f)) { BodyEmotes(state) }
            }
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
                if (state.liveShot == "head") BodyEmotes(state)
                BodyStatusPanels(state, role, now)
                if (state.liveShot != "head") BodyEmotes(state)
            }
        }
    }
}

@Composable
private fun BodyStatusPanels(state: AppState, role: Int?, now: Long) {
    val t = LocalTheme.current
    val a = state.telemetry?.frames?.actor
    val v = a?.vitals
    val env = a?.environment
    val metrics = bodyMetrics(v).associateBy { it.icon }
    val healthFraction = v?.health?.fraction
    val healthCritical = (healthFraction ?: 1.0) < 0.3
    val health = BodyMetricSpec(
        BodyMetricIcon.Health, stringResource(R.string.health), healthFraction,
        v?.health?.current?.let { Fmt.num(it) } ?: "—", "",
        v?.health?.max?.let { "${stringResource(R.string.of_word)} ${Fmt.num(it)}" }, healthCritical,
        if (healthCritical) stringResource(R.string.low) else null,
    )
    InstrumentSection(stringResource(R.string.player_status), role?.let { stringResource(it) }) {
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val narrow = maxWidth < 440.dp
            val dial = (maxWidth * .33f).coerceIn(88.dp, 164.dp)
            Row(Modifier.fillMaxWidth().padding(vertical = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(if (narrow) 6.dp else 14.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    VitalReadout(metrics.getValue(BodyMetricIcon.Oxygen))
                    VitalReadout(metrics.getValue(BodyMetricIcon.Water))
                }
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    HealthDial(health, dial)
                    PulseReadout(metrics.getValue(BodyMetricIcon.Pulse))
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    VitalReadout(metrics.getValue(BodyMetricIcon.Temperature))
                    VitalReadout(metrics.getValue(BodyMetricIcon.Food))
                }
            }
        }
    }
    if (state.liveShot != "mission") MissionPanels(state, now)
    if (state.liveShot != "activity") ActivityPanel(state)
    Spacer(Modifier.height(16.dp))
    val breathable = env?.breathableAtmosphere
    InstrumentSection(stringResource(R.string.environment_and_body)) {
        val readings = listOf(
            Triple(BodyMetricIcon.Gravity, stringResource(R.string.gravity), Fmt.num(v?.gravity, 2) + if (v?.gravity != null) " g" else ""),
            Triple(BodyMetricIcon.Pressure, stringResource(R.string.pressure), Fmt.num(v?.pressure, 2) + if (v?.pressure != null) " " + stringResource(R.string.unit_atm) else ""),
            Triple(BodyMetricIcon.Temperature, stringResource(R.string.outside), Fmt.num(env?.externalTemperature, 1) + if (env?.externalTemperature != null) " °C" else ""),
            Triple(BodyMetricIcon.Radiation, stringResource(R.string.radiation), Fmt.num(env?.ambientRadiationRate, 3) + if (env?.ambientRadiationRate != null) " R/s" else ""),
        )
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            SimpleGrid(readings, if (maxWidth >= 400.dp) 4 else 2, 8.dp, 8.dp) { (icon, label, value) ->
                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                        Canvas(Modifier.size(16.dp)) { drawBodyMetricIcon(icon, t.accent, t.text, t.caution) }
                        QText(label, 12.sp, t.dim)
                    }
                    QText(value, 17.sp, t.text)
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            val airColor = if (breathable == false) t.caution else t.text
            Canvas(Modifier.size(18.dp)) { drawBodyMetricIcon(BodyMetricIcon.Air, airColor, t.text, t.caution) }
            QText(stringResource(R.string.air), 12.sp, t.dim)
            QText(breathable?.let { stringResource(if (it) R.string.breathable else R.string.not_breathable) } ?: "—",
                13.sp, airColor, FontWeight.SemiBold)
        }
        if ((v?.intoxicationLevel ?: 0) > 0) Warning(stringResource(R.string.intoxication) + " · " + v?.intoxicationLevel)
        if (breathable == false) Warning(stringResource(R.string.helmet_on))
    }
}

private fun activityLabel(kind: String?) = when (kind) {
    "shop" -> R.string.live_shop
    "insurance" -> R.string.live_insurance
    "delivery" -> R.string.live_delivery
    "recovery" -> R.string.live_recovery
    "medical" -> R.string.live_medical
    "hangar" -> R.string.live_hangar
    "death" -> R.string.live_death
    "kill" -> R.string.live_kill
    else -> null
}

@Composable
private fun ActivityPanel(state: AppState) {
    val items = state.telemetry?.frames?.activity.orEmpty()
    if (!state.showActivity || items.isEmpty()) return
    InstrumentSection(stringResource(R.string.live_activity)) {
        items.take(20).forEach { event ->
            activityLabel(event.kind)?.let {
                QText(listOfNotNull(event.time, stringResource(it), event.detail?.takeIf(String::isNotBlank))
                    .joinToString(" · "), 13.sp)
            }
        }
    }
}

internal val LocalMissionBlueprint = androidx.compose.runtime.compositionLocalOf<(String) -> Unit> { {} }

@Composable
internal fun MissionPanels(state: AppState, now: Long) {
    val t = LocalTheme.current
    val telemetry = state.telemetry ?: return
    val state5 = telemetry.frames?.actor?.state
    val tracked = state5?.trackedContract
    val missions = state5?.missions ?: listOfNotNull(tracked?.details?.copy(status = "tracked", revision = tracked.revision))
    val clock = telemetry.gameTime(now, state.receivedTelemetryMs)
    missions.forEach { contract ->
        if (contract.title.isNullOrBlank() && contract.currentObjective?.text.isNullOrBlank() && contract.giverName.isNullOrBlank()) return@forEach
        androidx.compose.runtime.key(contract.contractId) { MissionRow(contract, clock) }
    }
    val location = state5?.location
    val names = location?.hierarchy.orEmpty().mapNotNull { it.displayName?.takeIf(String::isNotBlank) }
    val jurisdiction = location?.jurisdiction?.displayName?.takeIf(String::isNotBlank)
    // armistice_zone is a plain bool: LIVE 5.0.205 sent false in New Babbage (19.12), so "false" is not proof of
    // "no armistice". Only a true value is shown.
    if (location?.logArmistice == true || location?.monitored != null || location?.privateProperty != null || names.isNotEmpty() || jurisdiction != null || location?.armisticeZone == true || (state5?.crimeStat ?: 0) > 0) {
        Spacer(Modifier.height(16.dp))
        InstrumentSection(stringResource(R.string.location)) {
            if (names.isNotEmpty()) QText(names.takeLast(3).joinToString(" · "), 14.sp, t.text, maxLines = 2)
            jurisdiction?.let { QRow(stringResource(R.string.jurisdiction), it, size = 12.sp) }
            location?.monitored?.let { QRow(stringResource(R.string.live_monitored), yesNo(it)) }
            location?.privateProperty?.let { QRow(stringResource(R.string.live_property), yesNo(it)) }
            location?.armisticeZone?.takeIf { it || location.logArmistice == true }?.let { armistice ->
                Row(Modifier.background(t.hudPanelRaised).padding(horizontal = 7.dp, vertical = 5.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    GlyphIcon(Glyph.Octagon, if (armistice) t.accent else t.dim, 14.dp)
                    QText(stringResource(if (armistice) R.string.armistice_zone else R.string.no_armistice), 12.sp, t.text, FontWeight.SemiBold)
                }
            }
            state5?.crimeStat?.takeIf { it > 0 }?.let { crime ->
                Row(Modifier.background(t.caution.copy(alpha = .16f)).padding(horizontal = 7.dp, vertical = 5.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    GlyphIcon(Glyph.Octagon, t.caution, 14.dp)
                    QText(stringResource(R.string.crime_stat, crime), 12.sp, t.caution, FontWeight.SemiBold)
                }
            }
        }
    }
}

@Composable
private fun MissionRow(d: ContractDetails, now: Long) {
    val t = LocalTheme.current
    val open = LocalMissionBlueprint.current
    val status = when (d.status) {
        "active" -> R.string.live_active
        "done" -> R.string.live_done
        "failed" -> R.string.mission_failed
        "abandoned" -> R.string.live_abandoned
        else -> R.string.live_tracked
    }
    Spacer(Modifier.height(12.dp))
    InstrumentSection(stringResource(R.string.live_mission), stringResource(status)) {
        d.title?.let { QText(it, 15.sp, t.text, FontWeight.SemiBold) }
        d.giverName?.takeIf(String::isNotBlank)?.let { QRow(stringResource(R.string.giver), it, size = 13.sp) }
        d.currentObjective?.text?.takeIf(String::isNotBlank)?.let { text ->
            Crossfade(Triple(text, d.revision, d.objectiveState), animationSpec = tween(220), label = "objective") {
                QText(it.first, 17.sp, t.text, FontWeight.SemiBold)
            }
        }
        d.objectivesTotal?.takeIf { it > 0 }?.let { total ->
            val done = d.objectivesCompleted ?: 0
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Box(Modifier.weight(1f).height(5.dp).background(t.line)) {
                    Box(Modifier.fillMaxWidth((done.toFloat() / total).coerceIn(0f, 1f)).height(5.dp).background(t.accent))
                }
                QText("$done/$total", 13.sp)
            }
        }
        d.endsAtUnixMs?.takeIf { it > 0 }?.let { end ->
            if (end <= now) Warning(stringResource(R.string.live_overdue))
            else QRow(stringResource(R.string.time_left), timeLeft(end, now), size = 14.sp)
        }
        d.result?.let { QText(it, 13.sp) }
        d.reputation?.let { QRow(stringResource(R.string.live_rep), it, size = 13.sp) }
        val facts = listOfNotNull(d.reward?.let { "$it aUEC" }, d.missionType, d.systems?.joinToString(" · "))
        if (facts.any(String::isNotBlank)) QText(facts.filter(String::isNotBlank).joinToString(" · "), 14.sp)
        d.blueprints.orEmpty().forEach { bp ->
            bp.id?.let { id -> TextButtonQ(bp.name ?: id, { open(id) }) }
        }
    }
}

internal fun timeLeft(endUnixMs: Long, now: Long): String {
    val seconds = (endUnixMs - now).coerceAtLeast(0) / 1000
    return if (seconds >= 3600) "%d:%02d:%02d".format(seconds / 3600, seconds / 60 % 60, seconds % 60)
    else "%d:%02d".format(seconds / 60, seconds % 60)
}

@Composable
private fun HealthDial(health: BodyMetricSpec, diameter: Dp) {
    val t = LocalTheme.current
    val ink = if (health.critical) t.caution else t.accent
    Box(Modifier.size(diameter), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(diameter)) {
            val d = size.minDimension
            val inset = d * .055f
            val arc = Size(d - 2 * inset, d - 2 * inset)
            val stroke = Stroke(d * .032f)
            drawCircle(t.hudPanelRaised.copy(alpha = .6f), d * .40f)
            drawArc(t.line, 135f, 270f, false, Offset(inset, inset), arc, style = stroke)
            health.fraction?.let { drawArc(ink, 135f, 270f * it.coerceIn(0.0, 1.0).toFloat(),
                false, Offset(inset, inset), arc, style = stroke) }
            for (tick in 0..24) {
                val angle = Math.toRadians(135.0 + tick * 270.0 / 24)
                val axis = Offset(kotlin.math.cos(angle).toFloat(), kotlin.math.sin(angle).toFloat())
                drawLine(t.line, center + axis * (d * .475f), center + axis * (d * .495f), 1.dp.toPx())
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Canvas(Modifier.size(diameter * .13f)) { drawBodyMetricIcon(BodyMetricIcon.Health, ink, t.text, t.caution) }
            QText(health.value, (diameter.value * .27f).sp, t.text, FontWeight.Bold)
            QText(health.word ?: health.label, 11.sp, if (health.critical) ink else t.dim)
        }
    }
}

@Composable
private fun VitalReadout(metric: BodyMetricSpec) {
    val t = LocalTheme.current
    val ink = if (metric.critical) t.caution else when (metric.icon) {
        BodyMetricIcon.Water -> Color(0xFF79C9EA)
        BodyMetricIcon.Oxygen -> Color(0xFF7BCFB2)
        BodyMetricIcon.Food -> Color(0xFFE6BD72)
        else -> t.accent
    }
    Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
            Canvas(Modifier.size(16.dp)) { drawBodyMetricIcon(metric.icon, ink, t.text, t.caution) }
            QText(metric.label, 12.sp, t.dim)
        }
        QText(metric.value + if (metric.value == "—") "" else metric.unit, 22.sp, t.text, FontWeight.SemiBold)
        Canvas(Modifier.fillMaxWidth().height(2.dp)) {
            drawRect(t.line.copy(alpha = .5f))
            metric.fraction?.let { drawRect(ink, size = Size(size.width * it.coerceIn(0.0, 1.0).toFloat(), size.height)) }
        }
        metric.word?.let { QText(it, 11.sp, t.caution) }
    }
}

@Composable
private fun PulseReadout(pulse: BodyMetricSpec) {
    val t = LocalTheme.current
    val bpm = pulse.bpm
    val phase = if (bpm != null && bpm > 0) {
        rememberInfiniteTransition(label = "pulse").animateFloat(0f, 1f,
            infiniteRepeatable(tween((60000 / bpm).toInt().coerceIn(330, 1500),
                easing = androidx.compose.animation.core.LinearEasing)), label = "sweep").value
    } else 0f
    Row(Modifier.semantics { contentDescription = pulse.label },
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        Canvas(Modifier.size(24.dp)) {
            if (bpm != null && bpm > 0) {
                drawBodyMetricIcon(BodyMetricIcon.Pulse, if (pulse.critical) t.caution else t.hudSafe, t.text, t.caution, phase)
            } else drawLine(t.line, Offset(0f, size.height / 2), Offset(size.width, size.height / 2), 1.dp.toPx())
        }
        QText(pulse.value, 22.sp, t.text, FontWeight.SemiBold)
        if (bpm != null) QText(stringResource(R.string.body_bpm), 11.sp, t.dim)
    }
}

@Composable
private fun BodyEmotes(state: AppState) {
    val t = LocalTheme.current
    val catalog = state.controls
    if (catalog?.groups?.any { it.name == "Player" && it.buttons.isNotEmpty() } == true) {
        InstrumentSection(stringResource(R.string.live_player)) { ActionGrid(state, group = "Player") }
    }
    if (catalog?.groups?.any { it.name == "Head tracking & VR" && it.buttons.isNotEmpty() } == true) {
        var expanded by rememberSaveable { mutableStateOf(state.liveShot == "head") }
        FoldButton(stringResource(R.string.live_head), expanded) { expanded = !expanded }
        if (expanded) ActionGrid(state, group = "Head tracking & VR")
    }
    val buttons = catalog?.groups?.firstOrNull { it.name == "Emotes" }?.buttons.orEmpty()
    InstrumentSection(stringResource(R.string.control_group_emotes)) {
        if (buttons.isEmpty()) QText(stringResource(if (catalog == null) R.string.waiting_key_list else R.string.body_no_emotes), 13.sp, t.dim)
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            SimpleGrid(buttons, if (maxWidth >= 264.dp) 2 else 1, 6.dp, 4.dp) { b ->
                val enabled = catalog?.allowed == true && b.bound
                Row(Modifier.fillMaxWidth().background(t.hudPanelRaised.copy(alpha = if (enabled) 1f else .48f))
                    .clickable(enabled = enabled, role = androidx.compose.ui.semantics.Role.Button) { state.send(b.action) }
                    .heightIn(min = 48.dp).padding(horizontal = 8.dp, vertical = 3.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Box(Modifier.width(2.dp).height(16.dp).background(if (enabled) t.accent else t.line))
                    Column {
                        QText(controlButtonLabel(b), 14.sp, if (enabled) t.text else t.dim)
                        if (b.bound && b.source != "game") QText(b.binding, 11.sp, t.dim)
                    }
                }
            }
        }
        if (buttons.any { !it.bound }) QText(stringResource(R.string.body_unbound_hint), 12.sp, t.dim)
        ControlStatus(state)
    }
}

private enum class BodyMetricIcon { Health, Oxygen, Water, Food, Temperature, Pulse, Gravity, Air, Pressure, Radiation }

private data class BodyMetricSpec(
    val icon: BodyMetricIcon,
    val label: String,
    val fraction: Double?,
    val value: String,
    val unit: String,
    val sub: String? = null,
    val critical: Boolean = false,
    val word: String? = null,
    val bpm: Double? = null,
)

@Composable
private fun bodyMetrics(v: Vitals?): List<BodyMetricSpec> {
    fun percent(g: Gauge?) = g?.fraction?.let { "${Math.round(it * 100)}" } ?: "—"
    val low = stringResource(R.string.low)
    val high = stringResource(R.string.high)
    val water = v?.thirst?.fraction
    val food = v?.hunger?.fraction
    val oxygen = v?.oxygen?.fraction
    val temp = v?.bodyTemperature?.current
    val tempFraction = temp?.let { ((it - 33.0) / 8.0).coerceIn(0.0, 1.0) }
    val tempWord = temp?.let { if (it < 35.0) low else if (it > 38.5) high else null }
    val pulse = v?.heartRate
    val pulseFraction = pulse?.let { ((it - 40.0) / 140.0).coerceIn(0.0, 1.0) }
    val pulseWord = pulse?.let { if (it > 150.0) high else if (it in 0.0..45.0) low else null }
    return listOf(
        BodyMetricSpec(BodyMetricIcon.Oxygen, stringResource(R.string.oxygen), oxygen, percent(v?.oxygen), "%",
            critical = (oxygen ?: 1.0) < 0.25, word = if ((oxygen ?: 1.0) < 0.25) low else null),
        BodyMetricSpec(BodyMetricIcon.Water, stringResource(R.string.water), water, percent(v?.thirst), "%", critical = (water ?: 1.0) < 0.2,
            word = if ((water ?: 1.0) < 0.2) low else null),
        BodyMetricSpec(BodyMetricIcon.Food, stringResource(R.string.food), food, percent(v?.hunger), "%", critical = (food ?: 1.0) < 0.2,
            word = if ((food ?: 1.0) < 0.2) low else null),
        BodyMetricSpec(BodyMetricIcon.Temperature, stringResource(R.string.body_temp), tempFraction, temp?.let { Fmt.num(it, 1) } ?: "—", "°C",
            critical = tempWord != null, word = tempWord),
        BodyMetricSpec(BodyMetricIcon.Pulse, stringResource(R.string.pulse), pulseFraction, pulse?.let { Fmt.num(it) } ?: "—", "bpm",
            critical = pulseWord != null, word = pulseWord, bpm = pulse),
    )
}

private fun androidx.compose.ui.graphics.drawscope.DrawScope.drawBodyMetricIcon(
    icon: BodyMetricIcon,
    primary: androidx.compose.ui.graphics.Color,
    secondary: androidx.compose.ui.graphics.Color,
    warm: androidx.compose.ui.graphics.Color,
    phase: Float = 0f,
) {
    val w = size.width
    val h = size.height
    val sw = (minOf(w, h) * 0.065f).coerceAtLeast(2f)
    val round = Stroke(sw, cap = androidx.compose.ui.graphics.StrokeCap.Round,
        join = androidx.compose.ui.graphics.StrokeJoin.Round)
    when (icon) {
        BodyMetricIcon.Health -> {
            drawRoundRect(primary.copy(alpha = 0.22f), Offset(w * 0.35f, h * 0.05f), Size(w * 0.30f, h * 0.90f),
                androidx.compose.ui.geometry.CornerRadius(w * 0.05f))
            drawRoundRect(primary.copy(alpha = 0.22f), Offset(w * 0.05f, h * 0.35f), Size(w * 0.90f, h * 0.30f),
                androidx.compose.ui.geometry.CornerRadius(w * 0.05f))
            drawRect(secondary, Offset(w * 0.40f, h * 0.12f), Size(w * 0.20f, h * 0.76f))
            drawRect(secondary, Offset(w * 0.12f, h * 0.40f), Size(w * 0.76f, h * 0.20f))
        }
        BodyMetricIcon.Oxygen -> {
            val left = Path().apply {
                moveTo(w * 0.46f, h * 0.29f); cubicTo(w * 0.35f, h * 0.25f, w * 0.10f, h * 0.39f, w * 0.12f, h * 0.72f)
                cubicTo(w * 0.13f, h * 0.91f, w * 0.38f, h * 0.91f, w * 0.46f, h * 0.75f); close()
            }
            val right = Path().apply {
                moveTo(w * 0.54f, h * 0.29f); cubicTo(w * 0.65f, h * 0.25f, w * 0.90f, h * 0.39f, w * 0.88f, h * 0.72f)
                cubicTo(w * 0.87f, h * 0.91f, w * 0.62f, h * 0.91f, w * 0.54f, h * 0.75f); close()
            }
            drawPath(left, primary.copy(alpha = 0.25f)); drawPath(right, primary.copy(alpha = 0.25f))
            drawPath(left, primary, style = round); drawPath(right, primary, style = round)
            drawLine(secondary, Offset(w / 2, h * 0.08f), Offset(w / 2, h * 0.60f), sw * 0.75f)
            drawLine(warm, Offset(w / 2, h * 0.40f), Offset(w * 0.32f, h * 0.58f), sw * 0.55f)
            drawLine(warm, Offset(w / 2, h * 0.40f), Offset(w * 0.68f, h * 0.58f), sw * 0.55f)
        }
        BodyMetricIcon.Water -> {
            val p = Path().apply {
                moveTo(w / 2, h * 0.05f); cubicTo(w * 0.42f, h * 0.25f, w * 0.18f, h * 0.48f, w * 0.18f, h * 0.66f)
                cubicTo(w * 0.18f, h * 0.88f, w * 0.34f, h * 0.98f, w / 2, h * 0.98f)
                cubicTo(w * 0.66f, h * 0.98f, w * 0.82f, h * 0.88f, w * 0.82f, h * 0.66f)
                cubicTo(w * 0.82f, h * 0.48f, w * 0.58f, h * 0.25f, w / 2, h * 0.05f); close()
            }
            drawPath(p, primary.copy(alpha = 0.30f))
            drawPath(p, primary, style = round)
            drawArc(secondary.copy(alpha = 0.9f), 155f, 72f, false,
                Offset(w * 0.30f, h * 0.42f), Size(w * 0.40f, h * 0.38f), style = Stroke(sw * 0.55f))
        }
        BodyMetricIcon.Food -> {
            drawCircle(primary.copy(alpha = 0.30f), w * 0.25f, Offset(w * 0.39f, h * 0.60f))
            drawCircle(primary.copy(alpha = 0.30f), w * 0.25f, Offset(w * 0.63f, h * 0.60f))
            drawCircle(primary, w * 0.25f, Offset(w * 0.39f, h * 0.60f), style = round)
            drawCircle(primary, w * 0.25f, Offset(w * 0.63f, h * 0.60f), style = round)
            drawLine(secondary, Offset(w * 0.50f, h * 0.38f), Offset(w * 0.58f, h * 0.10f), sw)
            drawOval(primary, Offset(w * 0.57f, h * 0.08f), Size(w * 0.25f, h * 0.14f))
        }
        BodyMetricIcon.Temperature -> {
            drawLine(secondary, Offset(w * 0.50f, h * 0.12f), Offset(w * 0.50f, h * 0.72f), sw * 1.7f)
            drawLine(primary, Offset(w * 0.50f, h * 0.38f), Offset(w * 0.50f, h * 0.72f), sw * 0.85f)
            drawCircle(secondary, w * 0.20f, Offset(w * 0.50f, h * 0.77f))
            drawCircle(primary, w * 0.13f, Offset(w * 0.50f, h * 0.77f))
            drawLine(primary, Offset(w * 0.68f, h * 0.26f), Offset(w * 0.84f, h * 0.26f), sw * 0.5f)
            drawLine(primary, Offset(w * 0.68f, h * 0.46f), Offset(w * 0.80f, h * 0.46f), sw * 0.5f)
        }
        BodyMetricIcon.Pulse -> {
            val points = listOf(
                0.00f to 0.55f, 0.23f to 0.55f, 0.35f to 0.30f, 0.49f to 0.82f,
                0.62f to 0.44f, 0.72f to 0.55f, 1.00f to 0.55f,
            )
            fun yAt(x: Float): Float {
                val pair = points.zipWithNext().firstOrNull { x >= it.first.first && x <= it.second.first }
                    ?: return points.last().second
                val q = (x - pair.first.first) / (pair.second.first - pair.first.first)
                return pair.first.second + (pair.second.second - pair.first.second) * q
            }
            val p = Path().apply {
                moveTo(points.first().first * w, points.first().second * h)
                points.drop(1).forEach { lineTo(it.first * w, it.second * h) }
            }
            drawPath(p, primary.copy(alpha = 0.18f), style = round)
            for (i in 14 downTo 1) {
                val x = phase - i * 0.018f
                if (x >= 0f) drawCircle(primary.copy(alpha = (15 - i) / 18f), sw * (0.18f + (15 - i) * 0.018f), Offset(x * w, yAt(x) * h))
            }
            drawCircle(secondary.copy(alpha = 0.95f), sw * 0.72f, Offset(phase * w, yAt(phase) * h))
            drawCircle(primary.copy(alpha = 0.35f), sw * 1.45f, Offset(phase * w, yAt(phase) * h))
        }
        BodyMetricIcon.Gravity -> {
            drawCircle(secondary, w * 0.11f, Offset(w * 0.50f, h * 0.18f))
            drawLine(primary, Offset(w * 0.50f, h * 0.31f), Offset(w * 0.50f, h * 0.66f), sw)
            drawLine(primary, Offset(w * 0.50f, h * 0.40f), Offset(w * 0.27f, h * 0.53f), sw * 0.8f)
            drawLine(primary, Offset(w * 0.50f, h * 0.40f), Offset(w * 0.73f, h * 0.53f), sw * 0.8f)
            drawLine(primary, Offset(w * 0.50f, h * 0.64f), Offset(w * 0.34f, h * 0.88f), sw * 0.8f)
            drawLine(primary, Offset(w * 0.50f, h * 0.64f), Offset(w * 0.66f, h * 0.88f), sw * 0.8f)
            drawLine(warm, Offset(w * 0.12f, h * 0.94f), Offset(w * 0.88f, h * 0.94f), sw * 0.5f)
        }
        BodyMetricIcon.Air -> drawBodyMetricIcon(BodyMetricIcon.Oxygen, primary, secondary, warm, phase)
        BodyMetricIcon.Pressure -> {
            drawCircle(primary.copy(alpha = 0.16f), w * 0.27f, Offset(w / 2, h / 2))
            drawCircle(secondary, w * 0.11f, Offset(w / 2, h / 2), style = Stroke(sw * 0.7f))
            for (i in 0 until 8) {
                val a = Math.toRadians((i * 45.0) - 90.0)
                drawLine(primary, Offset(w / 2 + kotlin.math.cos(a).toFloat() * w * 0.19f, h / 2 + kotlin.math.sin(a).toFloat() * h * 0.19f),
                    Offset(w / 2 + kotlin.math.cos(a).toFloat() * w * 0.42f, h / 2 + kotlin.math.sin(a).toFloat() * h * 0.42f), sw * 0.65f)
            }
        }
        BodyMetricIcon.Radiation -> {
            drawCircle(secondary, w * 0.09f, Offset(w / 2, h / 2))
            val box = Size(w * 0.56f, h * 0.56f)
            val top = Offset(w * 0.22f, h * 0.22f)
            listOf(-118f, 2f, 122f).forEach { start ->
                drawArc(primary, start, 56f, false, top, box, style = Stroke(w * 0.13f))
            }
            drawCircle(warm.copy(alpha = 0.22f), w * 0.44f, Offset(w / 2, h / 2), style = Stroke(sw * 0.45f))
        }
    }
}

// ------------------------------------------------------------------------------------------- Controls

/**
 * "Controls": one tap = one key press in the game, sent through the PC. The PC decides nothing: it presses the
 * bound key once, only if the owner allowed it there and the game window is in front.
 */
@Composable
fun ControlsScreen(state: AppState) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val context = state.telemetry?.context ?: "unknown"
    val cat = state.controls
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        QText(stringResource(R.string.controls_intro), sz.m, t.dim)
    }
    ControlStatus(state)
    if (cat == null) {
        QText(stringResource(R.string.waiting_key_list), sz.l, t.dim)
        return
    }
    // only what fits the situation (on foot there is nothing to press in a ship)
    val groups = cat.groups.filter { g ->
        when (context) {
            "on_foot" -> g.name == "Emotes"
            "eva", "dead", "downed" -> false
            "turret" -> g.name == "Combat"
            "vehicle" -> g.name == "Flight" || g.name == "Systems" || g.name == "Power"
            else -> g.name != "Emotes"
        }
    }
    if (groups.isEmpty()) QText(stringResource(R.string.controls_not_in_ship), sz.l, t.dim)
    val cols = if (sz.phone) 2 else 4
    groups.forEach { g ->
        QSection(controlGroupLabel(g.name)) {
            if (g.name == "Emotes" && g.buttons.none { it.bound }) {
                QText(stringResource(R.string.control_emotes_bind_hint), sz.s, t.dim)
            }
            SimpleGrid(g.buttons.filterNot { it.action == "v_ifcs_core_toggle" || it.action.startsWith("v_transform_") ||
                it.action.startsWith("v_enter_remote_turret_") || it.holdable == true }, cols, hSpacing = 10.dp, vSpacing = 10.dp) { b ->
                QControl(state, b, cat.allowed, controlHint(state, b.hint))
            }
        }
    }
}
