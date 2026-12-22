package com.minitools.scsignature

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.abs

/** Parsed once per process: the index is ~3.6 MB of JSON and the pager recomposes this page often. */
private val oreFiltersSaver = Saver<OreFilters, String>(
    save = { kotlinx.serialization.json.Json.encodeToString(OreFilters.serializer(), it) },
    restore = { kotlinx.serialization.json.Json.decodeFromString(OreFilters.serializer(), it) },
)
private object BlueprintIndexCache {
    private val cached = java.util.concurrent.ConcurrentHashMap<String, BpIndex>()
    fun peek(channel: String): BpIndex? = cached[channel]
    fun load(channel: String, read: () -> String): BpIndex? = cached[channel] ?: runCatching { BpIndex.parse(read()) }.getOrNull()?.also { cached[channel] = it }
}

/** The data's author agreed to exactly this attribution: it is not translated. */
const val BLUEPRINT_DATA = "Data: SCMDB (scmdb.net)"

/**
 * Blueprints tab: blueprint -> how to get it -> ingredient -> where to mine (best yield first, other
 * ingredients of the same blueprint marked "HERE TOO") -> the place with all its ores.
 * The tab scrolls by itself: one list state per page, restored on Back.
 */
@Composable
fun BlueprintsScreen(seedQuery: String?, padding: PaddingValues, seedSequence: Int = 0, onSeedConsumed: () -> Unit = {}, oresTab: Boolean = false, pcChannel: String? = null,
    seedBlueprint: String? = null, onBlueprintConsumed: () -> Unit = {}, onOpenOre: (String) -> Unit = {}, onOpenBlueprint: (String) -> Unit = {},
    userChannel: String = "live", onUserChannel: (String) -> Unit = {}) {
    val context = LocalContext.current
    val channel = if (pcChannel.isNullOrBlank()) userChannel else dataChannel(pcChannel)
    // The channel's index: cached instantly if already parsed, otherwise parsed off the main thread. No null flash on a channel change.
    var index by remember(channel) { mutableStateOf(BlueprintIndexCache.peek(channel)) }
    LaunchedEffect(channel) {
        if (index == null) index = withContext(Dispatchers.Default) {
            BlueprintIndexCache.load(channel) { context.assets.open("scmdb/$channel/blueprints.json").bufferedReader().use { it.readText() } }
        }
    }
    var mode by rememberSaveable { mutableStateOf(if (oresTab) "reference" else "blueprints") }
    var materialQuery by rememberSaveable { mutableStateOf("") }
    var referenceQuery by rememberSaveable { mutableStateOf("") }
    var byPlace by rememberSaveable { mutableStateOf(false) }
    var filters by rememberSaveable(stateSaver = oreFiltersSaver) { mutableStateOf(OreFilters()) }

    var query by rememberSaveable { mutableStateOf("") }
    var category by rememberSaveable { mutableStateOf(BpIndex.ALL) }
    var stackText by rememberSaveable(channel) { mutableStateOf("") }
    val stack = BpPage.decodeStack(stackText)
    val page = stack.lastOrNull() ?: BpPage.List
    fun go(next: BpPage) { stackText = BpPage.encodeStack(stack + next) }
    fun back() { stackText = BpPage.encodeStack(stack.dropLast(1)) }
    BackHandler(enabled = stack.isNotEmpty()) { back() }
    LaunchedEffect(seedQuery, seedSequence, index) { if (!seedQuery.isNullOrBlank() && index?.channel == channel) {
        mode = "reference"; filters = OreFilters()
        val name = index?.oreName(seedQuery)
        referenceQuery = if (name == null) seedQuery else ""
        stackText = if (name == null) "" else BpPage.encodeStack(listOf(BpPage.Resource(name)))
        onSeedConsumed()
    } }
    LaunchedEffect(seedBlueprint, index) {
        if (seedBlueprint != null && index?.channel == channel) {
            mode = "blueprints"; stackText = BpPage.encodeStack(listOf(BpPage.Blueprint(seedBlueprint))); onBlueprintConsumed()
        }
    }
    LaunchedEffect(index) {
        val data = index ?: return@LaunchedEffect
        LibraryShotRequest.current?.let { request ->
            LibraryShotRequest.current = null
            mode = request.mode; byPlace = request.byPlace; filters = filters.copy(method = request.method)
            stackText = when {
                request.ore != null -> BpPage.encodeStack(listOf(BpPage.Resource(request.ore)))
                request.place != null -> BpPage.encodeStack(listOf(BpPage.ReferencePlace(request.place)))
                request.material != null -> BpPage.encodeStack(listOf(BpPage.Resource(request.material)))
                else -> ""
            }
            return@LaunchedEffect
        }
        val request = BlueprintShotRequest.current ?: return@LaunchedEffect
        BlueprintShotRequest.current = null
        stackText = BpPage.encodeStack(shotStack(data, request))
    }

    val holder = rememberSaveableStateHolder()
    val data = index?.takeIf { it.channel == channel }
    holder.SaveableStateProvider(channel + ":" + if (page == BpPage.List) "list:$mode" else page.encode()) {
        var resourceUses by rememberSaveable(mode) { mutableStateOf(mode == "materials") }
        val listState = rememberLazyListState()
        LazyColumn(Modifier.fillMaxSize(), state = listState, contentPadding = padding,
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (data == null) {
                item { InstrumentSection(stringResource(R.string.bp_title), BLUEPRINT_DATA) { QText(stringResource(R.string.bp_loading), LocalSizes.current.m, LocalTheme.current.dim) } }
                return@LazyColumn
            }
            item(key = "credit") { Column {
                QText(BLUEPRINT_DATA + " · " + (data.dataChannel ?: data.channel).uppercase() + " " + data.gameVersion.substringBefore("-"), LocalSizes.current.s, LocalTheme.current.dim)
                if (pcChannel.isNullOrBlank()) Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf("live", "ptu").forEach { id -> Chip((if (id == channel) "✓ " else "") + id.uppercase(), id == channel) { onUserChannel(id) } }
                }
            } }
            when (page) {
                BpPage.List -> {
                    if (!oresTab) item(key = "modes") {
                        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            listOf("blueprints" to R.string.lib_blueprints, "materials" to R.string.lib_materials).forEach { (id, label) ->
                                Chip((if (mode == id) "✓ " else "") + stringResource(label), mode == id) { mode = id }
                            }
                        }
                    }
                    when (mode) {
                        "blueprints" -> listPage(data, query, { query = it }, category, { category = it }) { go(BpPage.Blueprint(it.id)) }
                        "materials" -> materialList(data, materialQuery, { materialQuery = it }) { go(BpPage.Resource(it)) }
                        else -> referenceList(data, referenceQuery, { referenceQuery = it }, byPlace, { byPlace = it }, filters, { filters = it }, { referenceQuery = "" },
                            { go(BpPage.Resource(it)) }, { go(BpPage.ReferencePlace(it)) })
                    }
                }
                is BpPage.Resource -> resourcePage(data, page.name, if (mode == "reference") filters else OreFilters(), resourceUses, { resourceUses = it }, ::back,
                    { if (oresTab) onOpenBlueprint(it.id) else go(BpPage.Blueprint(it.id)) }, { go(BpPage.ReferencePlace(it)) }, if (!oresTab) ({ onOpenOre(page.name) }) else null)
                is BpPage.ReferencePlace -> data.filteredPages(f = if (mode == "reference") filters else OreFilters()).firstOrNull { it.id == page.locationId }?.let { referencePlace(data, it, if (mode == "reference") filters else OreFilters(), ::back) { go(BpPage.Resource(it)) } }
                is BpPage.Blueprint -> data.blueprint(page.id)?.let { bp -> blueprintPage(data, bp, ::back) { name -> if (data.ore(name) != null) go(BpPage.Ore(bp.id, name)) else go(BpPage.Resource(name)) } }
                is BpPage.Ore -> data.blueprint(page.id)?.let { bp -> data.ore(page.ore)?.let { ore ->
                    orePage(data, bp, ore, ::back, { onOpenOre(ore.name) }) { go(BpPage.Location(bp.id, ore.name, it)) } } }
                is BpPage.Location -> data.blueprint(page.id)?.let { bp -> data.page(page.locationId)?.let { loc ->
                    locationPage(data, bp, page.ore, loc, ::back) } }
            }
        }
    }
}

// --- building blocks -----------------------------------------------------------------------------

@Composable
private fun methodLabel(method: String): String = when (method) {
    "ROC" -> stringResource(R.string.bp_method_roc)
    "hand" -> stringResource(R.string.bp_method_hand)
    else -> stringResource(R.string.bp_method_ship)
}

@Composable
private fun rockText(rock: BpRock, withShare: Boolean): String {
    var text = "${methodLabel(rock.method)} · ${stringResource(R.string.bp_rock, rock.rock)} ${BpFormat.percentRange(rock.min, rock.max)}"
    if (rock.hqMin != null) text += " (${stringResource(R.string.bp_hq, BpFormat.percentRange(rock.hqMin, rock.hqMax))})"
    if (withShare && rock.share != null) text += " · " + stringResource(R.string.bp_share, BpFormat.number(rock.share))
    return text
}

/** A framed card; clickable ones carry a chevron so the action is not shown by colour alone. */
@Composable
private fun Card(onClick: (() -> Unit)? = null, content: @Composable () -> Unit) {
    val t = LocalTheme.current
    Row(
        Modifier.fillMaxWidth().background(t.panel).border(1.dp, t.line)
            .let { if (onClick != null) it.clickable(onClick = onClick) else it }
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) { content() }
        if (onClick != null) QText("›", LocalSizes.current.l, t.accent, FontWeight.Bold, modifier = Modifier.padding(start = 10.dp))
    }
}

/** A word in a frame: the "HERE TOO" mark is a framed word with a ◆, never a colour alone (owner is colour-blind). */
@Composable
private fun Chip(text: String, strong: Boolean = false, onClick: (() -> Unit)? = null) {
    val t = LocalTheme.current
    QText(text, LocalSizes.current.s, if (strong) t.accent else t.text, if (strong) FontWeight.Bold else FontWeight.Medium,
        maxLines = 2,
        modifier = Modifier.border(1.dp, if (strong) t.accent else t.line).background(if (strong) t.accent.copy(alpha = 0.10f) else t.panel)
            .let { if (onClick != null) it.clickable(onClick = onClick) else it }
            .padding(horizontal = 8.dp, vertical = 3.dp))
}

@Composable
private fun SectionTitle(title: String, trailing: String? = null) {
    val t = LocalTheme.current; val size = LocalSizes.current
    Column(Modifier.fillMaxWidth().padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.Bottom) {
            QText(title.uppercase(), size.s, t.dim, FontWeight.SemiBold, tracking = 1.6f, maxLines = 2, modifier = Modifier.weight(1f))
            trailing?.let { QText(it.uppercase(), size.s, t.dim, maxLines = 1) }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(3.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.width(24.dp).height(2.dp).background(t.accent))
            Box(Modifier.weight(1f).height(1.dp).background(t.line))
        }
    }
}

@Composable
private fun PageHeader(title: String, subtitle: String?, onBack: () -> Unit) {
    val t = LocalTheme.current; val size = LocalSizes.current
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        QText(stringResource(R.string.bp_back), size.m, t.accent, FontWeight.Bold,
            modifier = Modifier.clickable(onClick = onBack).padding(vertical = 6.dp).padding(end = 24.dp))
        QText(title, size.l, t.text, FontWeight.Bold, maxLines = 3)
        subtitle?.takeIf { it.isNotBlank() }?.let { QText(it, size.s, t.dim, maxLines = 3) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Facts(rarity: String?, signatures: Map<String, Double>, instability: Double?, resistance: Double?) {
    val t = LocalTheme.current; val size = LocalSizes.current
    val facts = buildList {
        rarity?.let { add(stringResource(R.string.bp_rarity) to it.replaceFirstChar(Char::uppercase)) }
        signatures.forEach { (method, value) -> add("${stringResource(R.string.signature_caps)} · ${methodLabel(method)}" to BpFormat.number(value)) }
        instability?.let { add(stringResource(R.string.bp_instability) to BpFormat.number(it)) }
        resistance?.let { add(stringResource(R.string.bp_resistance) to BpFormat.signedPercent(it)) }
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(18.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        facts.forEach { (label, value) ->
            Column {
                QText(label.uppercase(), size.s, t.dim, tracking = 0.8f, maxLines = 1)
                QText(value, size.m, t.text, FontWeight.SemiBold, maxLines = 1)
            }
        }
    }
}

// --- pages ---------------------------------------------------------------------------------------

@OptIn(ExperimentalLayoutApi::class)
private fun LazyListScope.listPage(
    data: BpIndex, query: String, setQuery: (String) -> Unit, category: String, setCategory: (String) -> Unit,
    open: (BpBlueprint) -> Unit,
) {
    val rows = data.search(query, category)
    item(key = "head") {
        val t = LocalTheme.current; val size = LocalSizes.current
        InstrumentSection(stringResource(R.string.bp_title)) {
            OutlinedTextField(query, setQuery, Modifier.fillMaxWidth(), singleLine = true,
                placeholder = { QText(stringResource(R.string.bp_search), size.m, t.dim) },
                colors = OutlinedTextFieldDefaults.colors(focusedTextColor = t.text, unfocusedTextColor = t.text,
                    focusedBorderColor = t.accent, unfocusedBorderColor = t.line, cursorColor = t.accent))
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                data.categories.forEach { name ->
                    val label = if (name == BpIndex.ALL) stringResource(R.string.bp_all) else name
                    val on = name == category
                    Chip(if (on) "✓ $label" else label, strong = on) { setCategory(name) }
                }
            }
            QText(stringResource(R.string.bp_count, rows.size), size.s, t.dim)
        }
    }
    if (rows.isEmpty()) item(key = "none") { QText(stringResource(R.string.bp_none), LocalSizes.current.m, LocalTheme.current.dim) }
    items(rows, key = { it.id }) { row ->
        val t = LocalTheme.current; val size = LocalSizes.current
        Card(onClick = { open(row) }) {
            QText(row.name, size.m, t.text, FontWeight.SemiBold, maxLines = 2)
            if (row.detail.isNotEmpty()) QText(row.detail, size.s, t.dim, maxLines = 2)
            FlowRow(Modifier.padding(top = 3.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                row.materialNames.forEach { Chip(it) }
            }
        }
    }
}

internal fun LazyListScope.blueprintPage(data: BpIndex, bp: BpBlueprint, back: () -> Unit, openOre: (String) -> Unit) {
    item(key = "head") { PageHeader(bp.name, bp.detail, back) }
    item(key = "quality") { QualityPlanner(data.slots(bp), bp.id) }
    item(key = "ingredients") { SectionTitle(stringResource(R.string.bp_ingredients)) }
    items(bp.materials.size, key = { "m$it" }) { i ->
        val material = bp.materials[i]
        val t = LocalTheme.current; val size = LocalSizes.current
        Card(onClick = { openOre(material.name) }) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                QText((if (material.alternative) stringResource(R.string.lib_or) + " " else "") + material.name, size.m, if (material.mineable) t.text else t.dim, FontWeight.SemiBold, maxLines = 1, modifier = Modifier.weight(1f))
                QText(BpFormat.quantity(material), size.m, t.text, FontWeight.SemiBold, maxLines = 1)
            }
            val extra = listOfNotNull(material.slot,
                material.minQuality?.takeIf { it > 1 }?.let { stringResource(R.string.bp_min_quality, BpFormat.number(it)) })
            if (extra.isNotEmpty()) QText(extra.joinToString(" · "), size.s, t.dim, maxLines = 1)
        }
    }
    item(key = "how") { SectionTitle(stringResource(R.string.bp_how_to_get)) }
    if (bp.missionGroups.isEmpty()) item(key = "nomissions") { QText(stringResource(R.string.bp_no_missions), LocalSizes.current.m, LocalTheme.current.dim) }
    items(bp.missionGroups.size, key = { "g$it" }) { i ->
        val group = bp.missionGroups[i]
        val t = LocalTheme.current; val size = LocalSizes.current
        val rep = stringResource(R.string.bp_rep, "\u0000"); val chance = stringResource(R.string.bp_chance, "\u0000")
        Card {
            QText(group.giver, size.m, t.accent, FontWeight.Bold, maxLines = 2)
            group.missions.forEach { mission ->
                Column(Modifier.padding(top = 4.dp)) {
                    QText(mission.name ?: "—", size.m, t.text, maxLines = 3)
                    val line = BpFormat.missionLine(mission, rep = { rep.replace("\u0000", it) }, chance = { chance.replace("\u0000", it) })
                    if (line.isNotEmpty()) QText(line, size.s, t.dim, maxLines = 2)
                }
            }
        }
    }
}

private fun LazyListScope.orePage(data: BpIndex, bp: BpBlueprint, ore: BpOre, back: () -> Unit, openReference: () -> Unit, openLocation: (String) -> Unit) {
    item(key = "head") {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            PageHeader(ore.name, stringResource(R.string.bp_where_for, bp.name), back)
            Facts(ore.rarity, ore.signatures, ore.instability, ore.resistance)
            Chip(stringResource(R.string.lib_open_reference), onClick = openReference)
        }
    }
    item(key = "where") { SectionTitle(stringResource(R.string.bp_where), ore.places.size.toString()) }
    items(ore.places, key = { it.locationId }) { place ->
        val t = LocalTheme.current; val size = LocalSizes.current
        val others = data.alsoHere(bp, ore.name, place.locationId)
        Card(onClick = { openLocation(place.locationId) }) {
            Row(verticalAlignment = Alignment.Bottom) {
                QText(place.title, size.m, t.text, FontWeight.SemiBold, maxLines = 2, modifier = Modifier.weight(1f, fill = false))
                place.locationType?.let { QText("  $it", size.s, t.dim, maxLines = 1) }
            }
            place.bestRockContent?.let { QText(rockText(it, withShare = true), size.s, t.dim, maxLines = 3) }
            if (others.isNotEmpty()) Box(Modifier.padding(top = 3.dp)) { Chip("◆ " + stringResource(R.string.bp_here_too, others.joinToString(", ")), strong = true) }
        }
    }
}

private fun LazyListScope.locationPage(data: BpIndex, bp: BpBlueprint, oreName: String, page: BpLocationPage, back: () -> Unit) {
    val wanted = listOf(oreName) + data.alsoHere(bp, oreName, page.id)
    val byName = page.ores.associateBy { it.name }
    item(key = "head") {
        PageHeader(page.title, listOfNotNull(page.locationType, stringResource(R.string.bp_for, bp.name)).joinToString(" · "), back)
    }
    item(key = "mine") {
        val t = LocalTheme.current; val size = LocalSizes.current
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            SectionTitle(stringResource(R.string.bp_for_this))
            Card {
                wanted.forEach { name ->
                    byName[name]?.rocks?.firstOrNull()?.let { best ->
                        Column(Modifier.padding(vertical = 2.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Chip("◆ $name", strong = true)
                            QText(rockText(best, withShare = true), size.s, t.text, maxLines = 3)
                        }
                    }
                }
            }
        }
    }
    item(key = "all") { SectionTitle(stringResource(R.string.bp_all_ores), page.ores.size.toString()) }
    items(page.ores, key = { it.name }) { ore ->
        val t = LocalTheme.current; val size = LocalSizes.current
        val mine = ore.name in wanted
        Card {
            Row(verticalAlignment = Alignment.CenterVertically) {
                QText((if (mine) "◆ " else "") + ore.name, size.m, if (mine) t.accent else t.text, FontWeight.SemiBold, maxLines = 1, modifier = Modifier.weight(1f))
                ore.rarity?.let { QText(it.replaceFirstChar(Char::uppercase), size.s, t.dim, maxLines = 1) }
            }
            ore.rocks.forEach { QText(rockText(it, withShare = true), size.s, t.text, maxLines = 3) }
            val stats = listOfNotNull(
                ore.instability?.let { "${stringResource(R.string.bp_instability)} ${BpFormat.number(it)}" },
                ore.resistance?.let { "${stringResource(R.string.bp_resistance)} ${BpFormat.signedPercent(it)}" },
                ore.signatures.values.takeIf { it.isNotEmpty() }?.let { v -> "RS ${v.joinToString("/") { BpFormat.number(it) }}" },
            )
            if (stats.isNotEmpty()) QText(stats.joinToString(" · "), size.s, t.dim, maxLines = 2)
        }
    }
    if (page.refineries.isNotEmpty()) {
        item(key = "ref") { SectionTitle(stringResource(R.string.bp_refineries, page.system ?: "")) }
        item(key = "reflist") {
            val t = LocalTheme.current; val size = LocalSizes.current
            Card {
                page.refineries.forEach { refinery ->
                    val bonus = wanted.mapNotNull { name ->
                        refinery.bonuses[name]?.let { "$name ${if (it > 0) "+" else if (it < 0) "−" else ""}${BpFormat.number(abs(it))}%" }
                    }
                    Row(Modifier.padding(vertical = 2.dp)) {
                        QText(refinery.name, size.m, if (bonus.isEmpty()) t.dim else t.text, maxLines = 2, modifier = Modifier.weight(1f))
                        if (bonus.isNotEmpty()) QText(bonus.joinToString(", "), size.s, t.text, maxLines = 2,
                            modifier = Modifier.widthIn(max = 220.dp).padding(start = 8.dp))
                    }
                }
            }
        }
    }
    item(key = "end") { Spacer(Modifier.height(8.dp)) }
}


@Composable
private fun LibrarySearch(query: String, setQuery: (String) -> Unit, material: Boolean = false) {
    val t = LocalTheme.current
    OutlinedTextField(query, setQuery, Modifier.fillMaxWidth(), singleLine = true,
        placeholder = { QText(stringResource(if (material) R.string.lib_search_material else R.string.lib_search), LocalSizes.current.m, t.dim) },
        colors = OutlinedTextFieldDefaults.colors(focusedTextColor = t.text, unfocusedTextColor = t.text,
            focusedBorderColor = t.accent, unfocusedBorderColor = t.line, cursorColor = t.accent))
}

private fun LazyListScope.materialList(data: BpIndex, query: String, setQuery: (String) -> Unit, open: (String) -> Unit) {
    val words = query.lowercase().split(Regex("\\s+")).filter { it.isNotBlank() }
    val rows = data.materialNames.filter { n -> words.all { it in n.lowercase() } }
    item { LibrarySearch(query, setQuery, true) }
    item { QText(stringResource(R.string.lib_results, rows.size), LocalSizes.current.s, LocalTheme.current.dim) }
    if (rows.isEmpty()) item { QText(stringResource(R.string.bp_none), LocalSizes.current.m, LocalTheme.current.dim) }
    items(rows, key = { "mat:$it" }) { name -> Card(onClick = { open(name) }) {
        QText(name, LocalSizes.current.m, LocalTheme.current.text, FontWeight.SemiBold)
        QText(stringResource(R.string.lib_uses, data.uses(name).size), LocalSizes.current.s, LocalTheme.current.dim)
    } }
}

@Composable
private fun locationType(type: String?): String = when (type) {
    "belt" -> stringResource(R.string.lib_type_belt); "lagrange" -> stringResource(R.string.lib_type_lagrange)
    "moon" -> stringResource(R.string.lib_type_moon); "planet" -> stringResource(R.string.lib_type_planet)
    "cluster" -> stringResource(R.string.lib_type_cluster); "cave" -> stringResource(R.string.lib_type_cave)
    "event" -> stringResource(R.string.lib_type_event); else -> type ?: "—"
}

private fun LazyListScope.referenceList(data: BpIndex, query: String, setQuery: (String) -> Unit,
    byPlace: Boolean, setByPlace: (Boolean) -> Unit, filters: OreFilters, setFilters: (OreFilters) -> Unit, clearQuery: () -> Unit,
    openOre: (String) -> Unit, openPlace: (String) -> Unit) {
    item {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf(false to R.string.lib_by_ore, true to R.string.lib_by_place).forEach { (value, label) ->
                    Chip((if (byPlace == value) "✓ " else "") + stringResource(label), byPlace == value) { setByPlace(value) }
                }
            }
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf(BpIndex.ALL, "ship", "ROC", "hand").forEach { id ->
                    val label = if (id == BpIndex.ALL) stringResource(R.string.bp_all) else methodLabel(id)
                    Chip((if (id == filters.method) "✓ " else "") + label, id == filters.method) { setFilters(filters.copy(method = id)) }
                }
            }
            OreFilterControls(data, filters, setFilters) { setFilters(OreFilters()); clearQuery() }
            LibrarySearch(query, setQuery)
        }
    }
    val ores = data.filteredOres(query, filters)
    val places = data.filteredPages(query, filters)
    val count = if (byPlace) places.size else ores.size
    item { QText(stringResource(R.string.lib_results, count), LocalSizes.current.s, LocalTheme.current.dim) }
    if (count == 0) item { QText(stringResource(R.string.bp_none), LocalSizes.current.m, LocalTheme.current.dim) }
    if (byPlace) items(places, key = { it.id }) { p -> Card(onClick = { openPlace(p.id) }) {
        QText(p.title, LocalSizes.current.m, LocalTheme.current.text, FontWeight.SemiBold, maxLines = 3)
        QText(locationType(p.locationType), LocalSizes.current.s, LocalTheme.current.dim)
    } } else items(ores, key = { it.name }) { o -> Card(onClick = { openOre(o.name) }) {
        QText(o.name, LocalSizes.current.m, LocalTheme.current.text, FontWeight.SemiBold)
        QText(stringResource(R.string.lib_places, o.places.size), LocalSizes.current.s, LocalTheme.current.dim)
    } }
}

@Composable
private fun ReferenceRock(rock: BpRock) {
    val chance = rock.share?.let { BpFormat.number(it) + "%" } ?: "—"
    QText("${methodLabel(rock.method)}${if (rock.rareGroup) " · " + stringResource(R.string.ores_rare_group) else ""} · ${rock.rock} · ${stringResource(R.string.lib_chance)}: $chance · ${stringResource(R.string.lib_share)}: ${BpFormat.percentRange(rock.min, rock.max)}",
        LocalSizes.current.s, LocalTheme.current.text, maxLines = 5)
}

private fun LazyListScope.resourcePage(data: BpIndex, name: String, filters: OreFilters, showUses: Boolean, setUses: (Boolean) -> Unit, back: () -> Unit,
    openBlueprint: (BpBlueprint) -> Unit, openPlace: (String) -> Unit, openReference: (() -> Unit)? = null) {
    val ore = data.ore(name)
    val places = data.filteredOres(f = filters).firstOrNull { it.name == name }?.places.orEmpty()
    val uses = data.uses(name)
    item {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            PageHeader(name, null, back)
            if (ore != null && openReference != null) Chip("ORES ›", onClick = openReference)
            ore?.let { Facts(it.rarity, it.signatures, it.instability, it.resistance)
                if (it.qualityBands.isNotEmpty()) {
                    QText(stringResource(R.string.ores_quality_bands), LocalSizes.current.s, LocalTheme.current.dim)
                    it.qualityBands.forEachIndexed { i, q ->
                        QText("${i + 1} · ${BpFormat.number(q)} / 1000", LocalSizes.current.s, LocalTheme.current.text)
                        androidx.compose.material3.LinearProgressIndicator(progress = { (q / 1000).toFloat() }, modifier = Modifier.fillMaxWidth())
                    }
                }
            }
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Chip((if (!showUses) "✓ " else "") + stringResource(R.string.bp_where) + " (${places.size})", !showUses) { setUses(false) }
                Chip((if (showUses) "✓ " else "") + stringResource(R.string.lib_blueprints) + " (${uses.size})", showUses) { setUses(true) }
            }
            if (!showUses) SectionTitle(stringResource(R.string.bp_where), stringResource(R.string.lib_places, places.size))
            if (!showUses) QText(stringResource(R.string.lib_probability_note), LocalSizes.current.s, LocalTheme.current.dim, maxLines = 8)
        }
    }
    if (!showUses && places.isEmpty()) item { QText(stringResource(R.string.lib_no_places), LocalSizes.current.m, LocalTheme.current.dim) }
    if (!showUses) items(places, key = { it.locationId }) { p -> Card(onClick = { openPlace(p.locationId) }) {
        QText(p.title, LocalSizes.current.m, LocalTheme.current.text, FontWeight.SemiBold, maxLines = 3)
        QText(locationType(p.locationType), LocalSizes.current.s, LocalTheme.current.dim)
        data.page(p.locationId)?.ores?.firstOrNull { it.name == name }?.let { filters.rocks(it) }?.forEach { ReferenceRock(it) }
    } }
    if (showUses) item { SectionTitle(stringResource(R.string.lib_used_in)) }
    if (showUses && uses.isEmpty()) item { QText(stringResource(R.string.lib_no_uses), LocalSizes.current.m, LocalTheme.current.dim) }
    if (showUses) items(uses, key = { it.id }) { bp -> Card(onClick = { openBlueprint(bp) }) {
        QText(bp.name, LocalSizes.current.m, LocalTheme.current.text, FontWeight.SemiBold, maxLines = 3)
        QText(bp.detail, LocalSizes.current.s, LocalTheme.current.dim, maxLines = 3)
    } }
}

private fun LazyListScope.referencePlace(data: BpIndex, page: BpLocationPage, filters: OreFilters, back: () -> Unit, openOre: (String) -> Unit) {
    item { PageHeader(page.title, locationType(page.locationType), back) }
    item { SectionTitle(stringResource(R.string.bp_all_ores)) }
    items(page.ores.filter { filters.rocks(it).isNotEmpty() }, key = { it.name }) { o ->
        Card(onClick = { openOre(o.name) }) {
            QText(o.name, LocalSizes.current.m, LocalTheme.current.text, FontWeight.SemiBold)
            filters.rocks(o).forEach { ReferenceRock(it) }
            QText(stringResource(R.string.lib_elsewhere, o.name), LocalSizes.current.s, LocalTheme.current.accent, maxLines = 2)
        }
    }
}

@Composable
private fun QualityPlanner(slots: List<BpQualitySlot>, id: String) {
    if (slots.isEmpty()) return
    var qualities by rememberSaveable(id) { mutableStateOf(slots.map { maxOf(500, it.minimumQuality) }) }
    val t = LocalTheme.current; val size = LocalSizes.current
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionTitle(stringResource(R.string.lib_quality))
        QText(stringResource(R.string.lib_quality_note), size.s, t.dim, maxLines = 4)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf(500, 750, 1000).forEach { q ->
                val on = slots.indices.all { qualities[it] == maxOf(q, slots[it].minimumQuality) }
                Chip((if (on) "✓ " else "") + "Q$q", on) { qualities = slots.map { maxOf(q, it.minimumQuality) } }
            }
        }
        slots.forEachIndexed { i, slot ->
            QText("${slot.name} · Q${qualities[i]} · min Q${slot.minimumQuality}", size.s, t.text, maxLines = 3)
            if (slot.minimumQuality < 1000) Slider(value = qualities[i].toFloat(),
                onValueChange = { v -> qualities = qualities.toMutableList().also { it[i] = v.toInt().coerceIn(slot.minimumQuality, 1000) } },
                valueRange = slot.minimumQuality.toFloat()..1000f)
        }
        SectionTitle(stringResource(R.string.lib_finished))
        val effects = BpQuality.effects(slots, qualities)
        effects.forEach { e -> QText("${e.name} · ${e.text}", size.m, t.text, maxLines = 3) }
        if (effects.isEmpty()) QText(stringResource(R.string.lib_no_effects), size.s, t.dim, maxLines = 4)
    }
}

@Composable
private fun OreFilterControls(data: BpIndex, f: OreFilters, set: (OreFilters) -> Unit, reset: () -> Unit) {
    var expanded by rememberSaveable { mutableStateOf(false) }
    Chip((if (expanded) "✓ " else "") + stringResource(R.string.ores_filters), expanded) { expanded = !expanded }
    if (!expanded) return
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterRow(stringResource(R.string.ores_system), listOf(BpIndex.ALL) + data.locationPages.mapNotNull { it.system }.distinct().sorted(), f.system, { if (it == BpIndex.ALL) stringResource(R.string.bp_all) else it }) { set(f.copy(system = it)) }
        FilterRow(stringResource(R.string.ores_location_type), listOf(BpIndex.ALL) + data.locationPages.mapNotNull { it.locationType }.distinct().sorted(), f.locationType, { if (it == BpIndex.ALL) stringResource(R.string.bp_all) else locationType(it) }) { set(f.copy(locationType = it)) }
        FilterRow(stringResource(R.string.bp_rarity), listOf(BpIndex.ALL) + rarityOrder.filter { r -> data.ores.values.any { it.rarity == r } }, f.rarity, { if (it == BpIndex.ALL) stringResource(R.string.bp_all) else it }) { set(f.copy(rarity = it)) }
        QText((if (f.chance > 0) "✓ " else "") + stringResource(R.string.ores_min_chance) + " ${BpFormat.number(f.chance)}%", LocalSizes.current.s, LocalTheme.current.text)
        Slider(f.chance.toFloat(), { set(f.copy(chance = it.toInt().toDouble())) }, valueRange = 0f..100f, steps = 99)
        QText((if (f.content > 0) "✓ " else "") + stringResource(R.string.ores_min_content) + " ${BpFormat.number(f.content)}%", LocalSizes.current.s, LocalTheme.current.text)
        Slider(f.content.toFloat(), { set(f.copy(content = it.toInt().toDouble())) }, valueRange = 0f..100f, steps = 99)
        Chip((if (f.refinery) "✓ " else "") + stringResource(R.string.ores_refinery), f.refinery) { set(f.copy(refinery = !f.refinery)) }
        Chip(stringResource(R.string.ores_reset), onClick = reset)
    }
    FilterRow(stringResource(R.string.ores_sort), listOf("name", "chance", "content", "rarity", "places"), f.sort, { id -> stringResource(when(id) {
        "chance" -> R.string.lib_chance; "content" -> R.string.lib_share; "rarity" -> R.string.bp_rarity; "places" -> R.string.ores_place_count; else -> R.string.ores_name
    }) }) { set(f.copy(sort = it)) }
}
@Composable
private fun FilterRow(title: String, values: List<String>, selected: String, label: @Composable (String) -> String, select: (String) -> Unit) {
    Column {
        QText(title, LocalSizes.current.s, LocalTheme.current.dim)
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            values.forEach { id -> Chip((if (id == selected) "✓ " else "") + label(id), id == selected) { select(id) } }
        }
    }
}
