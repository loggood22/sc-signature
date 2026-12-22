package com.minitools.scsignature

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.clickable
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.DragInteraction
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first

/** Requests from the launching intent (debug / screenshots). */
class UiRequests {
    var tab by mutableStateOf<String?>(null)
    var overlay by mutableStateOf<String?>(null)
}

// the scanner is the product's main screen: first tab on phones and tablets
val TABS = listOf("ship", "scanner", "body", "blueprints", "ores")

@Composable
fun App(state: AppState, ui: UiRequests, cockpit: FontFamily?, setBars: (Int) -> Unit) {
    val spec = state.themeSpec()
    val theme = remember(spec.id, state.visualStyle) { UiTheme(spec, cockpit, state.visualStyle) }
    LaunchedEffect(theme.id) { setBars(theme.hudBg.toArgb()) }

    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { now = System.currentTimeMillis(); delay(1000) } }
    val displayNow = if (state.frozenDemo && state.lastMessageMs > 0) state.lastMessageMs else now

    var tab by rememberSaveable { mutableStateOf("ship") }
    var referenceSequence by rememberSaveable { mutableStateOf(0) }
    var blueprintSeed by rememberSaveable { mutableStateOf<String?>(null) }
    var blueprintQuery by rememberSaveable { mutableStateOf("") }
    var overlay by rememberSaveable { mutableStateOf<String?>(null) }
    val navigation = state.navigation
    val tabs = TABS.filter(navigation::permits)
    val visibleTab = tab.takeIf { it in tabs } ?: navigation.fallback()
    LaunchedEffect(visibleTab) { if (tab !in tabs) tab = visibleTab }

    // Debug previews of a specialist ship receive their simulated capability frame after composition.
    LaunchedEffect(ui.tab, tabs) {
        ui.tab?.let { requested ->
            if (requested in tabs) { tab = requested; ui.tab = null }
            else if (!state.demo || navigation.ship != null) ui.tab = null
        }
    }
    LaunchedEffect(ui.overlay) { ui.overlay?.let { overlay = it; ui.overlay = null } }

    // Consume each genuine gaming-context transition once. Manual navigation never arms a timer.
    var shipEdge by rememberSaveable { mutableLongStateOf(0L) }
    var shipPage by rememberSaveable { mutableStateOf(when (state.liveShot) {
        "ifcs" -> "systems"
        "weapon", "turret" -> "weapons"
        "data" -> "records"
        else -> "overview"
    }) }
    var handledMode by rememberSaveable { mutableLongStateOf(0L) }
    LaunchedEffect(state.modeSeq) {
        val seq = state.modeSeq.toLong()
        if (seq > 0 && seq != handledMode) {
            handledMode = seq
            // Mode can arrive before its telemetry. Do not veto it with the previous seat.
            val next = routeOnModeEdge(state.modeTab, state.routePrevious, state.autoRouteEnabled)
            if (next == "ship") {
                shipEdge = seq
                shipPage = shipPageFor(state.modeOperator)
            }
            if (next != null && next in tabs) tab = next
        }
    }

    val pager = key(tabs) { rememberPagerState(initialPage = tabs.indexOf(visibleTab).coerceAtLeast(0)) { tabs.size } }
    LaunchedEffect(pager, visibleTab) {
        val i = tabs.indexOf(visibleTab)
        if (i >= 0 && pager.currentPage != i) pager.scrollToPage(i)
    }
    LaunchedEffect(pager) {
        pager.interactionSource.interactions.collect { event ->
            if (event is DragInteraction.Stop || event is DragInteraction.Cancel) {
                snapshotFlow { pager.isScrollInProgress }.first { !it }
                tabs.getOrNull(pager.settledPage)?.let { if (it != tab) { tab = it } }
            }
        }
    }

    // interface language: the whole tree reads strings through this context (Settings → Language, no restart)
    val baseContext = LocalContext.current
    val orePrefs = remember(baseContext) { baseContext.getSharedPreferences("ore-library", 0) }
    var libraryChannel by rememberSaveable { mutableStateOf(orePrefs.getString("channel", "live") ?: "live") }
    val baseConfig = LocalConfiguration.current
    val localized = remember(state.language, baseConfig, baseContext) { Lang.wrap(baseContext, baseConfig, state.language) }

    BoxWithConstraints(Modifier.fillMaxSize().background(theme.hudBg).safeDrawingPadding()) {
        val wide = maxWidth >= 720.dp
        CompositionLocalProvider(
            LocalMissionBlueprint provides { id -> blueprintSeed = id; tab = "blueprints" },
            LocalContext provides localized, LocalConfiguration provides localized.resources.configuration,
            LocalInstrumentLayout provides state.instrumentLayout, LocalTheme provides theme, LocalSizes provides if (wide) Sizes.tablet else Sizes.phoneSizes,
        ) {
            Column(Modifier.fillMaxSize()) {
                Header(state, visibleTab, tabs, displayNow,
                    onTab = { tab = it },
                    onSettings = { overlay = "settings" }, onAbout = { overlay = "about" })
                LinkBanner(state, now, onPair = { overlay = "pair" })
                GameStrip(state)
                HorizontalPager(state = pager, modifier = Modifier.weight(1f).fillMaxWidth()) { page ->
                    Box(Modifier.fillMaxSize()) {
                        val shipOverview = tabs[page] == "ship"
                        // Blueprints scrolls by itself: one list per page of its chain, restored on Back.
                        if (tabs[page] in listOf("blueprints", "ores")) BlueprintsScreen(if (tabs[page] == "ores") blueprintQuery else null,
                            PaddingValues(horizontal = if (wide) 28.dp else 14.dp, vertical = 12.dp), referenceSequence, onSeedConsumed = { blueprintQuery = "" }, oresTab = tabs[page] == "ores",
                            pcChannel = if (state.phase is Phase.Connected || state.phase is Phase.Demo) (state.activeChannel ?: state.telemetry?.channel)?.channel else null,
                            seedBlueprint = if (tabs[page] == "blueprints") blueprintSeed else null, onBlueprintConsumed = { blueprintSeed = null },
                            onOpenOre = { blueprintQuery = it; referenceSequence++; tab = "ores" },
                            onOpenBlueprint = { blueprintSeed = it; tab = "blueprints" },
                            userChannel = libraryChannel, onUserChannel = { libraryChannel = it; orePrefs.edit().putString("channel", it).apply() })
                        else key(if (shipOverview) shipEdge else 0L) {
                            Column(
                                Modifier.fillMaxSize().verticalScroll(rememberScrollState())
                                    .padding(horizontal = if (wide) 28.dp else 14.dp, vertical = if (shipOverview) 6.dp else 12.dp),
                                verticalArrangement = Arrangement.spacedBy(if (shipOverview) 7.dp else if (wide) 22.dp else 18.dp),
                            ) {
                                when (tabs[page]) {
                                    "ship" -> ShipScreen(state, displayNow, shipPage)
                                    "scanner" -> ScannerScreen(state, displayNow) { ore -> blueprintQuery = ore; referenceSequence++; tab = "ores" }
                                    "body" -> BodyScreen(state, displayNow)
                                }
                            }
                        }
                    }
                }
                Footer(state)
            }
            val ov = overlay
            if (ov != null) {
                BackHandler { overlay = if (ov in setOf("diagnostics", "concept")) "settings" else null }
                Column(Modifier.fillMaxSize().background(theme.bg).clickable(enabled = false) {}.imePadding()) {
                    Box(Modifier.weight(1f)) {
                        when (ov) {
                            "settings" -> SettingsScreen(state, onClose = { overlay = null },
                                onAbout = { overlay = "about" }, onDiagnostics = { overlay = "diagnostics" }, onConcept = { overlay = "concept" })
                            "concept" -> ConceptScreen { overlay = "settings" }
                            "diagnostics" -> DiagnosticScreen(state) { overlay = "settings" }
                            "about" -> AboutScreen(onClose = { overlay = null })
                            "pair" -> PairScreen(state, onClose = { overlay = null })
                            else -> {}
                        }
                    }
                    Footer(state)
                }
            }
            MasterCautionOverlay(
                annunciators = state.telemetry?.vehicle?.annunciators,
                enabled = state.masterCautionEnabled,
                blinkingEnabled = state.masterCautionBlinking,
            )
            if (!state.firstStartNoticeSeen) FirstStartNotice { state.markFirstStartNoticeSeen() }
        }
    }
}

/** Tab title in the interface language (the id itself stays as it is: it is what the PC sends). */
@Composable
fun tabTitle(id: String): String = when (id) {
    "scanner" -> stringResource(R.string.tab_scanner)
    "ship" -> stringResource(R.string.tab_ship)
    "body" -> stringResource(R.string.tab_body)
    "ores" -> "ORES"
    "blueprints" -> stringResource(R.string.tab_blueprints)
    else -> id.replaceFirstChar { it.uppercaseChar() }
}

/** Cockpit abbreviations keep every destination visible at once on a portrait phone. */
@Composable
private fun tabCompactTitle(id: String): String = when (id) {
    "scanner" -> stringResource(R.string.tab_compact_scanner)
    "ship" -> stringResource(R.string.tab_compact_ship)
    "body" -> stringResource(R.string.tab_compact_body)
    "ores" -> "ORES"
    "blueprints" -> stringResource(R.string.tab_compact_blueprints)
    else -> id.take(4).uppercase()
}

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
private fun TabButton(
    id: String,
    selected: Boolean,
    off: Boolean = false,
    compact: Boolean = false,
    onClick: () -> Unit,
) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    // Keep every public destination in place so the bar does not jump.
    val visibility = remember { BringIntoViewRequester() }
    LaunchedEffect(selected) { if (selected) visibility.bringIntoView() }
    val click = if (off) ({}) else onClick              // a struck-through tab just does nothing (no pop-up note)
    val shape = RoundedCornerShape(6.dp)
    Column(
        Modifier.bringIntoViewRequester(visibility).width(IntrinsicSize.Max).widthIn(min = if (compact) 42.dp else 54.dp)
            .background(if (selected) t.hudAccent.copy(alpha = 0.12f) else androidx.compose.ui.graphics.Color.Transparent, shape)
            .clickable(onClick = click)
            .padding(horizontal = if (compact) 6.dp else 10.dp, vertical = if (sz.phone) 7.dp else 4.dp)
            .alpha(if (off) 0.45f else 1f),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        QText(if (compact) tabCompactTitle(id) else tabTitle(id).uppercase(), if (compact) 10.sp else if (sz.phone) sz.m else 14.sp,
            if (selected) t.text else t.dim, if (selected) FontWeight.Bold else FontWeight.Medium,
            tracking = if (compact) 0.7f else if (sz.phone) 2.2f else 1.6f, maxLines = 1,
            strike = off)
        Spacer(Modifier.height(if (sz.phone) 6.dp else 4.dp))
        // selected tab: a solid bar under it (shape, not only colour)
        Box(Modifier.fillMaxWidth().height(2.dp).background(if (selected) t.hudAccent else androidx.compose.ui.graphics.Color.Transparent))
    }
}

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun AutoChip(enabled: Boolean, update: (Boolean) -> Unit, compact: Boolean = false) {
    val t = LocalTheme.current
    val shape = RoundedCornerShape(6.dp)
    Box(Modifier.background(if (enabled) t.accent.copy(alpha = .18f) else t.hudPanel, shape)
        .border(1.dp, if (enabled) t.accent else t.line, shape)
        .combinedClickable(onLongClickLabel = stringResource(R.string.auto_disable),
            onLongClick = { if (enabled) update(false) }, onClick = { update(true) })   // on: back to the mode's tab
        .padding(horizontal = if (compact) 5.dp else 10.dp, vertical = 7.dp)) {
        QText(stringResource(if (enabled) R.string.auto_enabled else R.string.auto_disabled),
            if (compact) 10.sp else 12.sp, if (enabled) t.accent else t.dim, FontWeight.Bold, maxLines = 1)
    }
}

/** Short link word for the header: LINK OK · n s / DEMO DATA / … (the problem cases also get the banner). */
@Composable
fun linkWord(state: AppState, now: Long): Pair<String, Boolean> {
    val age = if (state.lastMessageMs > 0) ((now - state.lastMessageMs) / 1000).coerceAtLeast(0) else null
    return when (state.phase) {
        is Phase.Connected -> if (age != null && age <= 6) stringResource(R.string.link_ok, age.toInt()) to false
            else stringResource(R.string.link_pc_stopped) to true
        is Phase.Demo -> stringResource(R.string.link_demo) to false
        is Phase.NeedsPairing -> stringResource(R.string.link_not_paired) to true
        is Phase.Connecting -> stringResource(R.string.link_connecting) to false
        else -> stringResource(R.string.link_none) to true
    }
}

@Composable
private fun Header(
    state: AppState, tab: String, tabs: List<String>, now: Long,
    onTab: (String) -> Unit, onSettings: () -> Unit, onAbout: () -> Unit,
) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val roomyHeader = !sz.phone && LocalConfiguration.current.screenWidthDp >= 1000
    val onFoot = state.onFoot()
    val v = if (onFoot) null else state.telemetry?.vehicle
    val shipName = if (onFoot) stringResource(if (state.telemetry?.context == "eva") R.string.header_eva else R.string.header_on_foot)
        else v?.displayName ?: v?.name
    val (link, warn) = linkWord(state, now)
    val balance = state.telemetry?.frames?.actor?.state?.uecBalance?.let {
        stringResource(R.string.balance).uppercase() + "  " + Fmt.int(it) + " aUEC"
    }
    val underline = Modifier.drawBehind { drawLine(t.line, Offset(0f, size.height), Offset(size.width, size.height), 1.dp.toPx()) }

    @Composable
    fun actionButton(onClick: () -> Unit, content: @Composable () -> Unit) {
        val shape = RoundedCornerShape(7.dp)
        Box(
            Modifier.size(34.dp).background(t.hudPanel, shape).border(1.dp, t.hudLine, shape)
                .clickable(onClick = onClick),
            contentAlignment = Alignment.Center,
        ) { content() }
    }

    @Composable
    fun icons() {
        Row(horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            actionButton(onSettings) { Icon(Icons.Filled.Settings, contentDescription = stringResource(R.string.settings_title), tint = t.text, modifier = Modifier.size(19.dp)) }
            actionButton(onAbout) { Icon(Icons.Filled.Info, contentDescription = stringResource(R.string.about_title), tint = t.text, modifier = Modifier.size(19.dp)) }
        }
    }

    @Composable
    fun vehicleMark(vehicle: VehicleState?) {
        val vehicleMaker = vehicle?.manufacturerName ?: vehicle?.manufacturer?.takeIf { it.isNotEmpty() }
        val vehicleName = vehicle?.displayName ?: vehicle?.name
        val actualMaker = remember(vehicle?.theme, vehicleMaker, vehicle?.className) {
            Themes.forVehicle(state.themes, vehicle?.theme, vehicleMaker, vehicle?.className)
        }
        val hasManufacturerMark = vehicle != null && (actualMaker.id != "default" || vehicleMaker != null)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            // The Fankit marks have very different aspect ratios and generous built-in
            // clear space.  At the old 20-23 dp height several of them were effectively invisible.
            // Keep the asset untouched, but give it enough room to read in the cockpit header.
            if (hasManufacturerMark) {
                ManufacturerMark(if (sz.phone) 28.dp else 38.dp, actualMaker.id, vehicleMaker ?: actualMaker.name)
            }
            Column {
                // the mark (logo, or the maker's name once as text) + the model alone: never the maker twice
                val shownName = if (onFoot) shipName else vehicleName
                val model = if (hasManufacturerMark && shownName != null && !onFoot) headerModelName(shownName, vehicleMaker ?: actualMaker.name) else shownName
                if (model != null) QText(model.uppercase(), sz.m, t.text, FontWeight.SemiBold, tracking = 1.8f, maxLines = 1)
            }
        }
    }

    @Composable
    fun identity() {
        // Made By The Community in the corner (Fankit Guidelines 2): the asset as is, fully opaque
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            CommunityBadge(if (sz.phone) 34.dp else 40.dp)
            Column {
                QText("SC SIGNATURE", if (sz.phone) 14.sp else 15.sp, t.text, FontWeight.Bold, tracking = 2.2f, maxLines = 1)
                QText(stringResource(R.string.header_community_telemetry), 9.sp, t.dim, FontWeight.SemiBold, tracking = 1.3f, maxLines = 1)
                (state.activeChannel ?: state.telemetry?.channel)?.let { channel ->
                    QText(channel.shortLabel(), 10.sp, t.dim, FontWeight.SemiBold, tracking = 1.1f, maxLines = 1)
                }
            }
        }
    }

    @Composable
    fun statusChip() {
        val shape = RoundedCornerShape(8.dp)
        Row(
            Modifier.background(t.hudPanel, shape).border(1.dp, if (warn) t.caution.copy(alpha = 0.65f) else t.hudLine, shape)
                .padding(horizontal = 10.dp, vertical = 5.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            GlyphIcon(if (warn) Glyph.Triangle else Glyph.Check, if (warn) t.caution else t.hudSafe, 15.dp)
            QText(link, 12.sp, if (warn) t.caution else t.text, FontWeight.SemiBold, tracking = 1.1f, maxLines = 1)
        }
    }

    @Composable
    fun statusBlock(showBalance: Boolean = false) {
        Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(2.dp)) {
            statusChip()
            if (showBalance && balance != null) QText(balance, if (roomyHeader) 16.sp else 11.sp, t.hudAccent, FontWeight.SemiBold,
                tracking = 1.2f, maxLines = 1, modifier = Modifier.padding(end = 3.dp, top = 2.dp))
        }
    }

    @Composable
    fun navigationStrip(compact: Boolean) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.weight(1f).horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(if (compact) 6.dp else 8.dp),
                verticalAlignment = Alignment.CenterVertically) {
                tabs.forEach { id ->
                    TabButton(id, id == tab, state.unavailable(id), compact) { onTab(id) }
                }
            }
            AutoChip(state.autoRouteEnabled, state::updateAutoRouting, compact)
        }
    }

    if (roomyHeader) {
        Column(underline.fillMaxWidth().background(t.hudPanel).padding(horizontal = 20.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                identity()
                Box(Modifier.width(1.dp).height(24.dp).background(t.line))
                AnimatedContent(
                    targetState = v,
                    transitionSpec = { fadeIn(tween(450)) togetherWith fadeOut(tween(450)) },
                    contentKey = { it?.displayName ?: it?.name },
                    label = "header ship transition",
                ) { vehicle -> vehicleMark(vehicle) }
                Spacer(Modifier.weight(1f))
                icons()
                statusBlock(showBalance = true)
            }
            navigationStrip(compact = false)
        }
    } else {
        Column(underline.fillMaxWidth().background(t.hudPanel).padding(start = 14.dp, end = 8.dp, top = 8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Box(Modifier.weight(1f)) { identity() }
                icons()
            }
            Row(Modifier.fillMaxWidth().padding(top = 8.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                AnimatedContent(
                    targetState = v,
                    transitionSpec = { fadeIn(tween(450)) togetherWith fadeOut(tween(450)) },
                    contentKey = { it?.displayName ?: it?.name },
                    label = "header ship transition compact",
                ) { vehicle -> vehicleMark(vehicle) }
                Spacer(Modifier.weight(1f))
                statusBlock(showBalance = true)
            }
            Box(Modifier.fillMaxWidth().padding(top = 6.dp, bottom = 7.dp)) { navigationStrip(compact = true) }
        }
    }
}

/**
 * Connection problems in words plus a distinct glyph per state (never colour alone). Hidden while all is well.
 * Without a link it carries the big "Pair with the PC" button: the code entry opens straight from here (owner 25.11).
 */
@Composable
private fun LinkBanner(state: AppState, now: Long, onPair: () -> Unit) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val age = if (state.lastMessageMs > 0) ((now - state.lastMessageMs) / 1000).coerceAtLeast(0) else null
    val searching = when {
        state.localNetworkBlockedHint -> stringResource(R.string.vpn_lan_blocked_hint)
        state.hasPairing -> stringResource(R.string.banner_searching)
        else -> stringResource(R.string.home_not_paired)
    }
    val stopped = if (age != null) stringResource(R.string.banner_pc_stopped_age, age.toInt()) else stringResource(R.string.banner_pc_stopped)
    val (glyph, text, warn) = when (val p = state.phase) {
        is Phase.Connected -> if (age != null && age <= 6) return
            else Triple(Glyph.Triangle, stopped, true)
        is Phase.Demo -> return
        is Phase.NeedsPairing -> Triple(Glyph.Lock, p.why, true)
        is Phase.Connecting -> Triple(Glyph.Link, stringResource(R.string.banner_connecting, p.name), false)
        is Phase.Failed -> if (state.serverName != null)
            Triple(Glyph.Link, stringResource(R.string.banner_lost, p.error), true)
        else Triple(Glyph.Search, "$searching · ${p.error}", true)
        else -> if (state.pairingPending) Triple(Glyph.Search, stringResource(R.string.pair_searching_pc), false)
            else Triple(Glyph.Search, searching, true)
    }
    Row(
        Modifier.fillMaxWidth().padding(horizontal = if (sz.phone) 12.dp else 24.dp, vertical = 8.dp)
            .background(if (warn) t.caution.copy(alpha = 0.10f) else t.hudPanel, RoundedCornerShape(8.dp))
            .border(1.dp, if (warn) t.caution.copy(alpha = 0.55f) else t.hudLine, RoundedCornerShape(8.dp))
            .padding(horizontal = 14.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        GlyphIcon(glyph, if (warn) t.caution else t.text, 20.dp)
        QText(text, sz.m, if (warn) t.caution else t.text, FontWeight.SemiBold, maxLines = 3, modifier = Modifier.weight(1f))
        if (showPairButton(state.phase, state.pairingPending)) PairWithPcButton(onPair)
    }
}

/** The home screen's way to pair: big, only while there is no link (and no pairing already running). */
internal fun showPairButton(phase: Phase, pairingPending: Boolean): Boolean =
    phase !is Phase.Connected && phase !is Phase.Demo && !pairingPending

@Composable
private fun PairWithPcButton(onClick: () -> Unit) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    Box(
        Modifier.background(t.accent, RoundedCornerShape(8.dp)).defaultMinSize(minHeight = 48.dp)
            .clickable(onClick = onClick).padding(horizontal = 18.dp, vertical = 12.dp),
        contentAlignment = Alignment.Center,
    ) {
        QText(stringResource(R.string.home_pair_button).uppercase(), sz.m, t.bg, FontWeight.Bold, tracking = 1.4f, maxLines = 1)
    }
}

/**
 * The trademark notice, always visible on every tab and page (Fankit Guidelines 2b: "a visible location, in a
 * legible font size and color, no less than 10 point ... a navigation area that is always visible"): one thin
 * strip, exactly 10 sp (it grows with the system font scale, never below 10), muted but readable. The Made By
 * The Community logo is in the header (Guidelines 2: "the corner"), the full disclaimer of Agreement 2g in About
 * and once at the first start (owner 25.11: the old badge strip took too much of the screen).
 */
@Composable
fun Footer(state: AppState) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    val updated = if (state.lastMessageMs > 0) stringResource(R.string.footer_updated, Fmt.clock(state.lastMessageMs / 1000.0)) else null
    val top = Modifier.drawBehind { drawLine(t.line, Offset(0f, 0f), Offset(size.width, 0f), 1.dp.toPx()) }
    Row(top.fillMaxWidth().background(t.hudPanel).padding(horizontal = if (sz.phone) 12.dp else 24.dp, vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        QText(Legal.trademarks, LEGAL_NOTICE_SP, t.dim, maxLines = 2, modifier = Modifier.weight(1f))
        if (updated != null) QText(updated, LEGAL_NOTICE_SP, t.dim, maxLines = 1)
        if (state.phase is Phase.Demo) {
            QText("DEMO", LEGAL_NOTICE_SP, t.accent, FontWeight.Bold, tracking = 1.4f, maxLines = 1)
        }
    }
}

/** Fankit Guidelines 2b: "no less than 10 point font". sp = points of the system's text size, never smaller. */
val LEGAL_NOTICE_SP = 10.sp

/** The full Fankit Agreement 2g notice once, at the first start; closed by its button, not shown again. */
@Composable
fun FirstStartNotice(onClose: () -> Unit) {
    val t = LocalTheme.current
    val sz = LocalSizes.current
    Box(Modifier.fillMaxSize().background(androidx.compose.ui.graphics.Color.Black.copy(alpha = 0.6f)).clickable(enabled = false) {},
        contentAlignment = Alignment.Center) {
        Column(Modifier.widthIn(max = 560.dp).padding(24.dp).background(t.panel, RoundedCornerShape(10.dp))
            .border(1.dp, t.line, RoundedCornerShape(10.dp)).padding(22.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)) {
            CommunityBadge(64.dp)
            QText("SC Signature", sz.l, t.text, FontWeight.Bold)
            // the Fankit disclaimer stays in its original English wording (legal text)
            QText(Legal.disclaimer, 14.sp, t.text)
            QText(stringResource(R.string.about_terms), 14.sp, t.dim)
            Box(Modifier.align(Alignment.End)) { TextButtonQ(stringResource(R.string.first_start_ok), onClose) }
        }
    }
}

@Composable
private fun GameStrip(state: AppState) {
    val t = LocalTheme.current
    val tel = state.telemetry
    val error = if (tel?.status == "unauthenticated") stringResource(R.string.live_auth) else state.lastResult?.reason
    val game = tel?.takeIf { frame ->
        (state.phase is Phase.Demo || state.phase is Phase.Connected) &&
            (frame.age?.get("game") ?: 0.0) <= 5.0 && frame.status !in listOf("off", "ended", "unavailable", "error")
    }?.frames?.game
    val debug = game?.debug
    val phase = when (game?.phase) {
        "MENU" -> stringResource(R.string.live_menu)
        "LOADING" -> stringResource(R.string.live_loading)
        "IN_GAME" -> stringResource(R.string.live_ingame)
        else -> null
    }
    val parts = listOfNotNull(
        phase,
        debug?.fps?.takeIf { it > 0 }?.let { Fmt.num(it) + " FPS" },
        debug?.network?.pingMs?.takeIf { it > 0 }?.let {
            stringResource(R.string.live_ping) + " " + Fmt.num(it) + " " + stringResource(R.string.live_ms)
        },
        debug?.network?.packetLossPercent?.takeIf { it > 0 }?.let {
            stringResource(R.string.live_loss) + " " + Fmt.num(it, 2) + "%"
        },
        debug?.shardName?.takeIf { it.isNotBlank() } ?: game?.logShard,
    )
    val metrics = debug?.takeIf { state.supportsV4 }?.let { performanceRows(it) }.orEmpty()
    if (error == null && parts.isEmpty() && metrics.isEmpty()) return
    var show by rememberSaveable { mutableStateOf(state.liveShot == "performance") }
    val enabled = metrics.isNotEmpty() && error == null
    if (enabled && show) {
        androidx.compose.ui.window.Dialog(onDismissRequest = { show = false }) {
            Column(Modifier.background(t.bg).verticalScroll(rememberScrollState()).padding(12.dp)) {
                InstrumentSection(stringResource(R.string.live_performance)) {
                    metrics.forEach { (label, value) -> QRow(label, value, size = 13.sp) }
                    TextButtonQ(stringResource(R.string.live_close), { show = false })
                }
            }
        }
    }
    Row(Modifier.fillMaxWidth().background(t.hudPanel)
        .then(if (enabled) Modifier.clickable { show = true } else Modifier)
        .padding(horizontal = 14.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
        if (error != null) GlyphIcon(Glyph.Triangle, t.caution, 14.dp)
        if (enabled) QText("▴", 12.sp, t.accent)
        QText(error ?: parts.joinToString("  ·  ").ifEmpty { stringResource(R.string.live_performance) }, 12.sp, if (error != null) t.caution else t.text,
            FontWeight.SemiBold, maxLines = 3)
    }
}

@Composable
private fun performanceRows(d: GameDebug): List<Pair<String, String>> {
    val ms = stringResource(R.string.live_ms)
    val mb = stringResource(R.string.live_mb)
    val bps = stringResource(R.string.live_bps)
    return listOfNotNull(
        d.fps?.let { "FPS" to Fmt.num(it, 2) },
        d.frameTimeMs?.let { stringResource(R.string.live_frame) to Fmt.num(it, 2) + " $ms" },
        d.mainThreadMs?.let { stringResource(R.string.live_main) to Fmt.num(it, 2) + " $ms" },
        d.renderThreadMs?.let { stringResource(R.string.live_render) to Fmt.num(it, 2) + " $ms" },
        d.gpuMs?.let { "GPU" to Fmt.num(it, 2) + " $ms" },
        d.vram?.usedMb?.let { stringResource(R.string.live_vram_used) to "$it $mb" },
        d.vram?.budgetMb?.let { stringResource(R.string.live_budget) to "$it $mb" },
        d.network?.bitsPerSecondIn?.let { stringResource(R.string.live_incoming) to "$it $bps" },
        d.network?.bitsPerSecondOut?.let { stringResource(R.string.live_outgoing) to "$it $bps" },
        d.server?.fps?.let { stringResource(R.string.live_server) to Fmt.num(it, 2) },
        d.server?.minFrameTimeMs?.let { stringResource(R.string.live_min) to Fmt.num(it, 2) + " $ms" },
        d.server?.maxFrameTimeMs?.let { stringResource(R.string.live_max) to Fmt.num(it, 2) + " $ms" },
        d.server?.hitchCount?.let { stringResource(R.string.live_hitches) to it.toString() },
        d.universeTimeUnixMs?.let { stringResource(R.string.live_universe) to java.time.Instant.ofEpochMilli(it).toString() },
    )
}
