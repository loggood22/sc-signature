package com.minitools.scsignature

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * The generated SCMDB blueprint index (shared/scmdb/{live,ptu}/blueprints.json, schema 2), read as is.
 * Every join — missions, ore places ordered by best yield, "what else of this blueprint is here" — is
 * made once by tools/update_scmdb.py; this file only looks things up and formats them, exactly like
 * sc_signature/blueprints.py (PC) and BlueprintIndex.swift (iOS).
 */
@Serializable
data class BpIndex(
    val schema: Int,
    val channel: String = "live",
    /** The set really in this folder when it is the nearest set of another channel (LIVE 5.0 before the mirror had it). */
    val dataChannel: String? = null,
    val gameVersion: String = "",
    val blueprints: List<BpBlueprint>,
    val ores: Map<String, BpOre> = emptyMap(),
    val routes: Map<String, Map<String, Map<String, List<String>>>> = emptyMap(),
    val locationPages: List<BpLocationPage> = emptyList(),
    val qualityProfiles: Map<String, List<BpQualitySlot>> = emptyMap(),
) {
    private val pagesById by lazy { locationPages.associateBy { it.id } }
    private val blueprintsById by lazy { blueprints.associateBy { it.id } }

    /** "All" first, then categories by how many blueprints they hold. */
    val categories: List<String> by lazy {
        val counts = blueprints.groupingBy { it.category ?: "Other" }.eachCount()
        listOf(ALL) + counts.keys.sortedWith(compareBy<String>({ -(counts[it] ?: 0) }, { it.lowercase() }))
    }

    /** Every word must appear in the name, manufacturer, category or an ingredient. */
    fun search(query: String, category: String = ALL): List<BpBlueprint> {
        val words = query.lowercase().split(' ').filter(String::isNotBlank)
        return blueprints.filter { row ->
            (category == ALL || row.category == category) && words.all { it in row.haystack }
        }
    }

    fun blueprint(id: String): BpBlueprint? = blueprintsById[id]
    fun ore(name: String): BpOre? = ores[name]
    fun page(id: String): BpLocationPage? = pagesById[id]

    /** Other ingredients of this blueprint found at the same place (precomputed in the importer). */
    fun alsoHere(blueprint: BpBlueprint, ore: String, locationId: String): List<String> =
        blueprint.routeKey?.let { routes[it]?.get(ore)?.get(locationId) }.orEmpty()

    val materialNames: List<String> by lazy { blueprints.flatMap { it.materialNames }.distinct().sortedBy { it.lowercase() } }
    fun uses(name: String) = blueprints.filter { name in it.materialNames }
    fun oreName(name: String) = ores.keys.firstOrNull { it.equals(name.substringBefore(" (").trim(), true) }
    fun slots(bp: BpBlueprint) = qualityProfiles[bp.qualityKey].orEmpty()
    fun referenceOres(query: String, method: String): List<BpOre> {
        val words = query.lowercase().split(Regex("\\s+")).filter { it.isNotBlank() }
        return ores.values.filter { ore ->
            val places = ore.places.filter { method == ALL || method in it.methods }
            val text = (listOf(ore.name) + places.map { it.title }).joinToString(" ").lowercase()
            places.isNotEmpty() && words.all { it in text }
        }.sortedBy { it.name.lowercase() }
    }
    fun referencePlaces(query: String, method: String): List<BpLocationPage> {
        val words = query.lowercase().split(Regex("\\s+")).filter { it.isNotBlank() }
        return locationPages.filter { p ->
            val ores = p.ores.filter { o -> o.rocks.any { method == ALL || it.method == method } }
            val text = (listOf(p.title) + ores.map { it.name }).joinToString(" ").lowercase()
            ores.isNotEmpty() && words.all { it in text }
        }.sortedBy { it.title.lowercase() }
    }

    companion object {
        const val SCHEMA = 2
        const val ALL = "All"
        private val json = Json { ignoreUnknownKeys = true }
        fun parse(text: String): BpIndex = json.decodeFromString(serializer(), text).also {
            require(it.schema == SCHEMA) { "unsupported SCMDB blueprint index ${it.schema}" }
        }
    }
}

@Serializable
data class BpBlueprint(
    val id: String,
    val name: String,
    val manufacturer: String? = null,
    val category: String? = null,
    val subtypeLabel: String? = null,
    val materials: List<BpMaterial> = emptyList(),
    val ores: List<String> = emptyList(),
    val routeKey: String? = null,
    val missionGroups: List<BpMissionGroup> = emptyList(),
    val qualityKey: String? = null,
) {
    val detail: String get() = listOfNotNull(category, subtypeLabel, manufacturer).joinToString(" · ")
    /** Ingredient names once each, in recipe order (a card's chips). */
    val materialNames: List<String> get() = materials.map { it.name }.distinct()
    internal val haystack: String by lazy {
        (listOfNotNull(name, manufacturer, category, subtypeLabel) + materials.map { it.name }).joinToString(" ").lowercase()
    }
}

@Serializable
data class BpMaterial(
    val name: String,
    val quantity: Double? = null,
    val unit: String = "SCU",
    val minQuality: Double? = null,
    val slot: String? = null,
    val mineable: Boolean = false,
    val alternative: Boolean = false,
)

@Serializable
data class BpMissionGroup(val giver: String, val missions: List<BpMission>)

@Serializable
data class BpMission(
    val name: String? = null,
    val rank: String? = null,
    val minimumReputation: Double? = null,
    val chance: Double? = null,
    val systems: List<String> = emptyList(),
)

@Serializable
data class BpOre(
    val name: String,
    val qualityBands: List<Double> = emptyList(),
    val rarity: String? = null,
    val instability: Double? = null,
    val resistance: Double? = null,
    val signatures: Map<String, Double> = emptyMap(),
    val places: List<BpPlace> = emptyList(),
)

@Serializable
data class BpPlace(
    val locationId: String,
    val system: String? = null,
    val location: String? = null,
    val locationType: String? = null,
    val methods: List<String> = emptyList(),
    val bestRock: String? = null,
    val bestMethod: String? = null,
    val bestMin: Double? = null,
    val bestMax: Double? = null,
    val hqMin: Double? = null,
    val hqMax: Double? = null,
    val rockShare: Double? = null,
) {
    val title: String get() = listOfNotNull(system, location).joinToString(" · ")
    val bestRockContent: BpRock? get() = bestRock?.let { BpRock(it, bestMethod ?: methods.firstOrNull() ?: "ship", bestMin, bestMax, hqMin, hqMax, rockShare) }
}

@Serializable
data class BpLocationPage(
    val id: String,
    val system: String? = null,
    val location: String? = null,
    val locationType: String? = null,
    val ores: List<BpLocationOre> = emptyList(),
    val refineries: List<BpRefinery> = emptyList(),
) {
    val title: String get() = listOfNotNull(system, location).joinToString(" · ")
}

@Serializable
data class BpLocationOre(
    val name: String,
    val rarity: String? = null,
    val instability: Double? = null,
    val resistance: Double? = null,
    val signatures: Map<String, Double> = emptyMap(),
    val methods: List<String> = emptyList(),
    val rocks: List<BpRock> = emptyList(),
)

/** One rock type at a place: the ore's share in it (all parts summed), its HQ part, and how common the rock is. */
@Serializable
data class BpRock(
    val rock: String,
    val method: String,
    val min: Double? = null,
    val max: Double? = null,
    val hqMin: Double? = null,
    val hqMax: Double? = null,
    val share: Double? = null,
    val rareGroup: Boolean = false,
)

@Serializable
data class BpRefinery(val name: String, val bonuses: Map<String, Double> = emptyMap())

/** The same words and numbers as sc_signature/blueprints.py and BlueprintIndex.swift. */
object BpFormat {
    /** 0.64 -> "0.64", 4.0 -> "4", 9.7 -> "9.7"; never more than three decimals, never a comma. */
    fun number(value: Double?): String {
        if (value == null) return ""
        val text = String.format(Locale.ROOT, "%.3f", value).trimEnd('0').trimEnd('.')
        return if (text == "-0" || text.isEmpty()) "0" else text
    }

    /** "0.64 SCU" for resources, "4 pcs" for item ingredients. */
    fun quantity(material: BpMaterial): String = material.quantity?.let { "${number(it)} ${material.unit}" }.orEmpty()

    fun percentRange(low: Double?, high: Double?): String = when {
        low == null || high == null -> ""
        low == high -> "${number(low)}%"
        else -> "${number(low)}–${number(high)}%"
    }

    /** SCMDB keeps resistance as a fraction: 0.95 -> "+95%", -0.4 -> "−40%". */
    fun signedPercent(fraction: Double?): String {
        if (fraction == null) return ""
        val value = (fraction * 100).roundToInt()
        return if (value == 0) "0%" else "${if (value > 0) "+" else "−"}${abs(value)}%"
    }

    /** "Jr. Contractor · rep 800 · Pyro, Stanton · 50% chance"; rep is left out at 0 (the entry rank). */
    fun missionLine(mission: BpMission, rep: (String) -> String = { "rep $it" }, chance: (String) -> String = { "$it% chance" }): String =
        listOfNotNull(
            mission.rank,
            mission.minimumReputation?.takeIf { it > 0 }?.let { rep(number(it)) },
            mission.systems.takeIf { it.isNotEmpty() }?.joinToString(", "),
            mission.chance?.takeIf { it > 0 && it < 1 }?.let { chance(number(it * 100)) },
        ).joinToString(" · ")
}


@Serializable
data class BpQualitySlot(val name: String, val minimumQuality: Int = 0, val modifiers: List<BpModifier> = emptyList())
@Serializable
data class BpModifier(val propertyKey: String, val propertyName: String = "", val startQuality: Int = 0,
    val endQuality: Int = 1000, val modifierAtStart: Double = 1.0, val modifierAtEnd: Double = 1.0, val additive: Boolean = false)
data class BpEffect(val name: String, val value: Double, val additive: Boolean) {
    val text: String get() = if (additive) String.format(Locale.ROOT, "%+.0f pips", value)
        else String.format(Locale.ROOT, "×%.3f · %+.2f%%", value, (value - 1) * 100)
}
object BpQuality {
    fun slotEffects(slot: BpQualitySlot, quality: Int): Map<String, BpEffect> {
        val q = quality.coerceIn(slot.minimumQuality, 1000)
        return slot.modifiers.filter { it.propertyKey.isNotBlank() }.groupBy { it.propertyKey }.mapValues { (_, raw) ->
            val rows = raw.sortedBy { it.startQuality }
            val m = rows.firstOrNull { q in it.startQuality..it.endQuality } ?: if (q < rows.first().startQuality) rows.first() else rows.last()
            val f = if (m.endQuality <= m.startQuality) 0.0 else ((q - m.startQuality).toDouble() / (m.endQuality - m.startQuality)).coerceIn(0.0, 1.0)
            BpEffect(m.propertyName.ifBlank { m.propertyKey }, m.modifierAtStart + f * (m.modifierAtEnd - m.modifierAtStart), m.additive)
        }
    }
    fun effects(slots: List<BpQualitySlot>, qualities: List<Int>): List<BpEffect> {
        val out = linkedMapOf<String, BpEffect>()
        slots.forEachIndexed { i, slot -> slotEffects(slot, qualities.getOrElse(i) { 500 }).forEach { (key, e) ->
            val previous = out[key]?.value ?: if (e.additive) 0.0 else 1.0
            out[key] = e.copy(value = previous + e.value - if (e.additive) 0 else 1)
        } }
        return out.values.map { if (it.additive) it.copy(value = it.value.roundToInt().toDouble()) else it }.sortedBy { it.name.lowercase() }
    }
}


internal fun dataChannel(value: String?): String = if (value?.uppercase() in listOf("PTU", "EPTU", "TECH-PREVIEW")) "ptu" else "live"
internal val rarityOrder = listOf("common", "uncommon", "rare", "epic", "legendary")
@Serializable
internal data class OreFilters(
    val system: String = BpIndex.ALL, val locationType: String = BpIndex.ALL,
    val method: String = BpIndex.ALL, val rarity: String = BpIndex.ALL,
    val chance: Double = 0.0, val content: Double = 0.0, val refinery: Boolean = false, val sort: String = "name",
) {
    fun rocks(o: BpLocationOre) = if (rarity != BpIndex.ALL && o.rarity != rarity) emptyList() else o.rocks.filter {
        (method == BpIndex.ALL || it.method == method) && (chance == 0.0 || (it.share ?: -1.0) >= chance) && (content == 0.0 || (it.min ?: -1.0) >= content)
    }
    fun page(p: BpLocationPage) = (system == BpIndex.ALL || p.system == system) && (locationType == BpIndex.ALL || p.locationType == locationType) && (!refinery || p.refineries.isNotEmpty())
    fun score(rocks: List<BpRock>, rarity: String?, count: Int): Double = when(sort) {
        "chance" -> rocks.maxOfOrNull { it.share ?: 0.0 } ?: 0.0
        "content" -> rocks.maxOfOrNull { it.min ?: 0.0 } ?: 0.0
        "rarity" -> rarityOrder.indexOf(rarity).toDouble()
        "places" -> count.toDouble()
        else -> 0.0
    }
}
internal fun BpIndex.filteredPages(query: String = "", f: OreFilters = OreFilters()): List<BpLocationPage> {
    val words = query.lowercase().split(Regex("\\s+")).filter { it.isNotBlank() }
    return locationPages.filter { f.page(it) }.map { p -> p.copy(ores = p.ores.mapNotNull { o ->
        f.rocks(o).takeIf { it.isNotEmpty() }?.let { o.copy(rocks = it) }
    }.sortedWith(compareByDescending<BpLocationOre> { f.score(it.rocks, it.rarity, ores[it.name]?.places?.size ?: 0) }.thenBy { it.name.lowercase() })) }
        .filter { p -> p.ores.isNotEmpty() && words.all { it in (p.title + " " + p.ores.joinToString(" ") { it.name }).lowercase() } }
        .sortedWith(compareByDescending<BpLocationPage> { p -> f.score(p.ores.flatMap { it.rocks }, p.ores.maxByOrNull { rarityOrder.indexOf(it.rarity) }?.rarity, p.ores.size) }.thenBy { it.title.lowercase() })
}
internal fun BpIndex.filteredOres(query: String = "", f: OreFilters = OreFilters()): List<BpOre> {
    val pages = filteredPages(f = f)
    val words = query.lowercase().split(Regex("\\s+")).filter { it.isNotBlank() }
    fun rocks(o: BpOre) = pages.flatMap { p -> p.ores.filter { it.name == o.name }.flatMap { it.rocks } }
    return ores.values.mapNotNull { o ->
        val ids = pages.filter { p -> p.ores.any { it.name == o.name } }.map { it.id }.toSet()
        val places = o.places.filter { it.locationId in ids }.sortedWith(compareByDescending<BpPlace> { p -> f.score(pages.first { it.id == p.locationId }.ores.first { it.name == o.name }.rocks, o.rarity, ids.size) }.thenBy { it.title.lowercase() })
        if (places.isEmpty() || !words.all { it in (o.name + " " + places.joinToString(" ") { it.title }).lowercase() }) null else o.copy(places = places)
    }.sortedWith(compareByDescending<BpOre> { f.score(rocks(it), it.rarity, it.places.size) }.thenBy { it.name.lowercase() })
}
