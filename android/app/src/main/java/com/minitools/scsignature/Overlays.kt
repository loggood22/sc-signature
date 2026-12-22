package com.minitools.scsignature

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Full-screen page over the tabs with a title and Done. Material widgets get the theme's dark colours. */
@Composable
fun OverlayPage(title: String, onClose: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val scheme = darkColorScheme(
        primary = t.accent, onPrimary = t.bg, surface = t.panel, onSurface = t.text, background = t.bg, onBackground = t.text,
        surfaceVariant = t.panel, onSurfaceVariant = t.dim, outline = t.line, secondary = t.accent, onSecondary = t.bg,
        surfaceContainer = t.panel,
    )
    MaterialTheme(colorScheme = scheme) {
        Column(Modifier.fillMaxSize()) {
            Row(
                Modifier.fillMaxWidth().instrumentFrame(t)
                    .padding(horizontal = if (sz.phone) 14.dp else 24.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                QText(title.uppercase(), sz.m, t.text, FontWeight.Bold, tracking = 3f, modifier = Modifier.weight(1f))
                TextButtonQ(stringResource(R.string.done), onClose)
            }
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = if (sz.phone) 14.dp else 28.dp, vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(22.dp),
            ) {
                Box(Modifier.widthIn(max = 900.dp)) { Column(verticalArrangement = Arrangement.spacedBy(22.dp), content = content) }
            }
        }
    }
}

@Composable
private fun QField(value: String, label: String, onChange: (String) -> Unit, numeric: Boolean = false,
                   focus: FocusRequester? = null) {
    val t = LocalTheme.current
    OutlinedTextField(
        value = value, onValueChange = onChange, singleLine = true,
        modifier = Modifier.fillMaxWidth().let { if (focus != null) it.focusRequester(focus) else it },
        label = { Text(label) },
        textStyle = TextStyle(fontFamily = t.family, fontSize = LocalSizes.current.m, color = t.text),
        keyboardOptions = KeyboardOptions(keyboardType = if (numeric) KeyboardType.NumberPassword else KeyboardType.Uri),
        colors = OutlinedTextFieldDefaults.colors(
            focusedTextColor = t.text, unfocusedTextColor = t.text, focusedBorderColor = t.accent, unfocusedBorderColor = t.line,
            cursorColor = t.text, focusedLabelColor = t.dim, unfocusedLabelColor = t.dim,
        ),
    )
}

/** Radio-like choice: filled circle + bold word when chosen, empty circle otherwise (shape, not colour). */
@Composable
private fun Choice(title: String, sub: String?, chosen: Boolean, onClick: () -> Unit) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        GlyphIcon(Glyph.Check, if (chosen) t.text else t.line, 18.dp, filled = chosen, holeColor = t.bg)
        Column(Modifier.weight(1f)) {
            QText(title, sz.m, t.text, if (chosen) FontWeight.Bold else FontWeight.Medium)
            if (sub != null) QText(sub, sz.s, t.dim)
        }
        if (chosen) QText(stringResource(R.string.selected_caps), sz.s, t.text, FontWeight.Bold, tracking = 1.5f)
    }
}

// ------------------------------------------------------------------------------------------- Pairing

/**
 * Code entry, the address fallback, the Pair button and the one answer to it. The same block in Settings and on
 * the page the home screen's "Pair with the PC" opens (there the code field gets the focus at once).
 */
@Composable
fun PairingBlock(state: AppState, entry: Boolean = true, focusCode: Boolean = false) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val focus = remember { FocusRequester() }
    if (entry) PairingEntry(state, focus, focusCode)
    // Exactly one answer per press, and only by the facts: established (the PC's data arrived) or why not.
    if (state.pairingPending) QText(stringResource(R.string.pair_searching_pc), sz.m, t.text, FontWeight.SemiBold)
    state.pairOutcome?.let { outcome ->
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            GlyphIcon(if (outcome.ok) Glyph.Check else Glyph.Lock, if (outcome.ok) t.accent else t.caution, 22.dp,
                      filled = outcome.ok, holeColor = t.bg)
            QText(outcome.text, sz.m, t.text, FontWeight.Bold, modifier = Modifier.weight(1f))
        }
    }
}

@Composable
private fun PairingEntry(state: AppState, focus: FocusRequester, focusCode: Boolean) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    QText(stringResource(R.string.connection_pair_hint), sz.s, t.dim)
    QField(state.codeDraft, stringResource(R.string.pair_code_field), state::updateCodeDraft, focus = focus)
    if (focusCode) LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
    // The address is the fallback only: shown when no PC was found (and said so), or once typed.
    if (state.pcNotFound || state.addressDraft.isNotBlank()) {
        if (state.pcNotFound && !state.pairingPending && state.pairOutcome == null)
            Warning(stringResource(R.string.pair_pc_not_found))
        QField(state.addressDraft, stringResource(R.string.pair_address_field), state::updateAddressDraft)
        QText(stringResource(R.string.pair_address_hint), sz.s, t.dim)
        // tester 25.11: different networks -> the phone on a USB cable with USB tethering connected at once
        QText(stringResource(R.string.pair_usb_tether_hint), sz.s, t.dim)
    }
    val code = state.codeDraft
    val address = state.addressDraft
    if (Pairing.normalize(code) != null && !state.pairingPending) {
        when {
            address.isNotBlank() -> TextButtonQ(stringResource(R.string.pair_with, address), { state.pair(code, address = address) })
            state.found.size > 1 -> state.found.forEach { pc ->
                TextButtonQ(stringResource(R.string.pair_with, pc.name), { state.pair(code, pc) })
            }
            else -> TextButtonQ(stringResource(R.string.pair_button), { state.pair(code) })
        }
    }
}

/** Opened straight from the home screen when there is no link: the code field has the focus. */
@Composable
fun PairScreen(state: AppState, onClose: () -> Unit) {
    OverlayPage(stringResource(R.string.pair_title), onClose) {
        QSection(stringResource(R.string.section_connection)) {
            PairingBlock(state, entry = state.pairOutcome?.ok != true, focusCode = true)
        }
    }
}

// ------------------------------------------------------------------------------------------- Settings

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(state: AppState, onClose: () -> Unit, onAbout: () -> Unit, onDiagnostics: () -> Unit, onConcept: () -> Unit) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    var confirmDisableLogs by rememberSaveable { mutableStateOf(false) }
    if (confirmDisableLogs) {
        AlertDialog(
            onDismissRequest = { confirmDisableLogs = false },
            title = { Text(stringResource(R.string.help_improve_disable_title)) },
            text = { Text(stringResource(R.string.help_improve_disable_confirm)) },
            confirmButton = { TextButtonQ(stringResource(R.string.delete_and_turn_off), {
                state.updateHelpImprove(false); confirmDisableLogs = false
            }) },
            dismissButton = { TextButtonQ(stringResource(R.string.cancel), { confirmDisableLogs = false }) },
        )
    }
    OverlayPage(stringResource(R.string.settings_title), onClose) {
        QSection(stringResource(R.string.section_connection)) {
            val phase = state.phase
            val searchingToPair = state.pairingPending && phase !is Phase.Connecting && phase !is Phase.Connected
            val status = when {
                searchingToPair -> stringResource(R.string.pair_searching_pc)
                phase is Phase.Connected -> stringResource(R.string.connection_connected, phase.name)
                phase is Phase.Connecting -> stringResource(R.string.connection_connecting, phase.name)
                phase is Phase.NeedsPairing -> phase.why
                phase is Phase.Failed -> stringResource(R.string.connection_retrying)
                phase is Phase.Demo -> stringResource(R.string.connection_demo)
                else -> stringResource(if (state.hasPairing) R.string.connection_waiting else R.string.connection_first)
            }
            val healthy = phase is Phase.Connected
            // a distinct glyph per state (check / magnifier / lock / link), never colour alone
            val glyph = when {
                healthy -> Glyph.Check
                searchingToPair -> Glyph.Search
                phase is Phase.NeedsPairing -> Glyph.Lock
                else -> Glyph.Link
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                GlyphIcon(glyph, if (healthy) t.accent else t.caution, 24.dp, filled = healthy, holeColor = t.bg)
                Column(Modifier.weight(1f)) {
                    QText(status, sz.m, t.text, FontWeight.SemiBold)
                    (phase as? Phase.Failed)?.let { QText(it.error, sz.s, t.text) }
                    QText(stringResource(R.string.connection_automatic_hint), sz.s, t.dim)
                }
            }
            if (state.localNetworkBlockedHint) Warning(stringResource(R.string.vpn_lan_blocked_hint))
            if (phase !is Phase.Demo) {
                var pairAnother by rememberSaveable { mutableStateOf(false) }
                if (healthy) TextButtonQ((if (pairAnother) "− " else "+ ") + stringResource(R.string.pair_another), { pairAnother = !pairAnother })
                PairingBlock(state, entry = !healthy || pairAnother)
            }
            state.paired.forEach { pc ->
                val now = pc.fp == state.connectedFp
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (now) GlyphIcon(Glyph.Check, t.accent, 18.dp, filled = true, holeColor = t.bg)
                    Column(Modifier.weight(1f)) {
                        QText(pc.name, sz.m, t.text, if (now) FontWeight.Bold else FontWeight.SemiBold)
                        QText(listOfNotNull(
                            stringResource(if (now) R.string.connection_connected_now else R.string.connection_paired_device),
                            pc.address,
                        ).joinToString(" · "), sz.s, t.dim)
                    }
                    TextButtonQ(stringResource(R.string.forget), { state.forget(pc) })
                }
            }
        }
        if (state.availableChannels.isNotEmpty()) {
            QSection(stringResource(R.string.section_game_channel)) {
                QText(stringResource(R.string.game_channel_hint), sz.s, t.dim)
                state.availableChannels.forEach { channel ->
                    val id = channel.channel ?: return@forEach
                    Choice(channel.shortLabel(), null, state.activeChannel?.channel == id) { state.setChannel(id) }
                }
            }
        }
        QSection(stringResource(R.string.section_tools)) {
            SettingSwitch(
                title = stringResource(R.string.help_improve),
                subtitle = stringResource(R.string.help_improve_hint),
                checked = state.helpImproveEnabled,
                onChecked = { enabled ->
                    if (enabled) state.updateHelpImprove(true) else confirmDisableLogs = true
                },
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    QText(stringResource(R.string.demo_data), sz.m, t.text, FontWeight.SemiBold)
                    QText(stringResource(R.string.demo_data_hint), sz.s, t.dim)
                }
                Switch(
                    checked = state.demo, onCheckedChange = { state.updateDemo(it) },
                    colors = SwitchDefaults.colors(checkedThumbColor = t.bg, checkedTrackColor = t.text, uncheckedThumbColor = t.dim,
                        uncheckedTrackColor = t.bg, uncheckedBorderColor = t.line),
                )
                Spacer(Modifier.width(8.dp))
                QText(onOff(state.demo), sz.s, t.text, FontWeight.Bold)
            }
            // wraps instead of squeezing the last button when the words are long (Russian)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                TextButtonQ(stringResource(R.string.diag_title), onDiagnostics)
                TextButtonQ(stringResource(R.string.about_title), onAbout)
                TextButtonQ(stringResource(R.string.concept_title), onConcept)
            }
        }
        QSection(stringResource(R.string.section_language)) {
            val base = LocalContext.current
            state.languages.forEach { code ->
                Choice(Lang.displayName(base, code), null, state.language == code) { state.updateLanguage(code) }
            }
        }
        QSection(stringResource(R.string.live_activity)) {
            SettingSwitch(title = stringResource(R.string.live_show_activity), subtitle = "",
                checked = state.showActivity, onChecked = state::updateActivity)
        }
        QSection(stringResource(R.string.caution_frame)) {
            SettingSwitch(
                title = stringResource(R.string.caution_frame),
                subtitle = stringResource(R.string.caution_frame_hint),
                checked = state.masterCautionEnabled,
                onChecked = state::updateMasterCautionEnabled,
            )
            SettingSwitch(
                title = stringResource(R.string.caution_blinking),
                subtitle = stringResource(R.string.caution_blinking_hint),
                checked = state.masterCautionBlinking,
                enabled = state.masterCautionEnabled,
                onChecked = state::updateMasterCautionBlinking,
            )
            QText(stringResource(R.string.caution_levels_hint), sz.s, t.text, FontWeight.SemiBold, maxLines = 3)
        }
        QSection(stringResource(R.string.instrument_layout)) {
            InstrumentLayout.entries.forEach { layout ->
                Choice(stringResource(layout.label), null, state.instrumentLayout == layout) { state.updateInstrumentLayout(layout) }
            }
        }
        SettingsFold(stringResource(R.string.section_visual_style)) {
            val styles = listOf(
                VisualStyles.FLIGHT to R.string.style_flight,
                VisualStyles.TACTICAL to R.string.style_tactical,
                VisualStyles.INDUSTRIAL to R.string.style_industrial,
                VisualStyles.GLASS to R.string.style_glass,
                VisualStyles.MANUFACTURER to R.string.style_manufacturer,
            )
            styles.forEach { (id, label) ->
                Choice(stringResource(label), stringResource(
                    when (id) {
                        VisualStyles.TACTICAL -> R.string.style_tactical_hint
                        VisualStyles.INDUSTRIAL -> R.string.style_industrial_hint
                        VisualStyles.GLASS -> R.string.style_glass_hint
                        VisualStyles.MANUFACTURER -> R.string.style_manufacturer_hint
                        else -> R.string.style_flight_hint
                    }), state.visualStyle == id) { state.updateVisualStyle(id) }
            }
        }
        SettingsFold(stringResource(R.string.section_theme)) {
            Choice(stringResource(R.string.theme_auto), stringResource(R.string.now_value, state.themeSpec().name), state.themeOverride == "auto") { state.updateThemeOverride("auto") }
            val checked = stringResource(R.string.theme_checked)
            state.themes.forEach { th ->
                Choice(th.name, if (th.verified) checked else null, state.themeOverride == th.id) {
                    state.updateThemeOverride(th.id)
                }
            }
        }
    }
}

@Composable
private fun SettingsFold(title: String, content: @Composable ColumnScope.() -> Unit) {
    var open by rememberSaveable { mutableStateOf(false) }
    InstrumentSection {
        TextButtonQ((if (open) "− " else "+ ") + title, { open = !open })
        if (open) content()
    }
}

/** Static design study. This screen deliberately receives no transport or command callbacks. */
@Composable
fun ConceptScreen(onClose: () -> Unit) {
    val t = LocalTheme.current
    OverlayPage(stringResource(R.string.concept_title), onClose) {
        InstrumentSection(stringResource(R.string.concept_simulated)) {
            QText(stringResource(R.string.concept_requires_api), 18.sp, t.caution, FontWeight.Bold)
            QText(stringResource(R.string.concept_caption), 15.sp, t.text)
        }
        InstrumentSection(stringResource(R.string.concept_loadout)) {
            QRow(stringResource(R.string.concept_sensor), "TRACK 04")
            QRow(stringResource(R.string.concept_storage), "12.4 km")
            QSegBar(0.5)
        }
    }
}

@Composable
fun DiagnosticScreen(state: AppState, onClose: () -> Unit) {
    val ctx = LocalContext.current
    OverlayPage(stringResource(R.string.diag_title), onClose) {
        InstrumentSection(stringResource(R.string.section_connection)) {
            QRow(stringResource(R.string.diag_found), state.found.size.toString())
            QRow(stringResource(R.string.diag_paired), state.paired.size.toString())
            if (state.localNetworkBlockedHint) Warning(stringResource(R.string.vpn_lan_blocked_hint))
        }
        QText(stringResource(if (state.helpImproveEnabled) R.string.send_connection_log_hint else R.string.send_connection_log_off_hint),
            LocalSizes.current.m, LocalTheme.current.dim)
        TextButtonQ(stringResource(R.string.send_connection_log), {
            val send = Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_SUBJECT, ctx.getString(R.string.send_connection_log_title))
                putExtra(Intent.EXTRA_TEXT, state.connectionDiagnosticReport())
            }
            ctx.startActivity(Intent.createChooser(send, ctx.getString(R.string.send_connection_log_title)))
        })
    }
}

@Composable
private fun SettingSwitch(
    title: String,
    subtitle: String,
    checked: Boolean,
    enabled: Boolean = true,
    onChecked: (Boolean) -> Unit,
) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            QText(title, sz.m, if (enabled) t.text else t.dim, FontWeight.SemiBold)
            QText(subtitle, sz.s, t.dim)
        }
        Switch(
            checked = checked, onCheckedChange = if (enabled) onChecked else null,
            colors = SwitchDefaults.colors(checkedThumbColor = t.bg, checkedTrackColor = t.text,
                uncheckedThumbColor = t.dim, uncheckedTrackColor = t.bg, uncheckedBorderColor = t.line),
        )
        Spacer(Modifier.width(8.dp))
        QText(onOff(checked), sz.s, if (enabled) t.text else t.dim, FontWeight.Bold)
    }
}

// ------------------------------------------------------------------------------------------- About

@Composable
fun AboutScreen(onClose: () -> Unit) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    OverlayPage(stringResource(R.string.about_privacy_title), onClose) {
        CommunityBadge(96.dp)
        QText(Legal.trademarks, 14.sp, t.text)
        QText("SC Signature", sz.l, t.text, FontWeight.Bold)
        QText(stringResource(R.string.about_text), sz.m, t.text)
        InstrumentSection(stringResource(R.string.about_privacy_head)) { QText(stringResource(R.string.legal_privacy), 14.sp, t.dim) }
        InstrumentSection(stringResource(R.string.about_security_head)) { QText(stringResource(R.string.legal_security), 14.sp, t.dim) }
        InstrumentSection(stringResource(R.string.about_rules_head)) { QText(stringResource(R.string.legal_game_rules), 14.sp, t.dim) }
        // the Fankit disclaimer stays in its original English wording (legal text)
        QText(Legal.disclaimer, 14.sp, t.dim)
        QText(stringResource(R.string.about_terms), 14.sp, t.dim)
        if (Fankit.isPresent) QText(stringResource(R.string.about_logos), 14.sp, t.dim)
        QText(stringResource(R.string.about_data), 14.sp, t.dim)
        QText(stringResource(R.string.about_font), 14.sp, t.dim)
        if (!Fankit.isPresent) QText(stringResource(R.string.about_no_fankit), 14.sp, t.dim)
        QText(stringResource(R.string.about_version, BuildInfo.version), sz.s, t.dim)
    }
}

object BuildInfo {
    val version: String = BuildConfig.VERSION_NAME
}
