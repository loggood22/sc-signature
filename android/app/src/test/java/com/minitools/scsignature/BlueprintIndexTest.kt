package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * The shipped SCMDB index and the shared formatting rules; tests/test_blueprints.py (PC) and
 * BlueprintIndexTests.swift (iOS) hold the same expectations on the same file.
 */
class BlueprintIndexTest {
    private val index by lazy {
        BpIndex.parse(File(System.getProperty("scsig.shared"), "scmdb/ptu/blueprints.json").readText())
    }
    private val cannon get() = index.blueprints.first { it.name == "10-Series Greatsword Cannon" }

    @Test fun ingredientsCarryUnits() {
        assertEquals(listOf("0.64 SCU", "0.09 SCU", "0.32 SCU"), cannon.materials.map(BpFormat::quantity))
        assertTrue(cannon.materials.all { it.mineable })
        val gem = index.blueprints.flatMap { it.materials }.first { it.unit == "pcs" }
        assertTrue(BpFormat.quantity(gem).endsWith(" pcs"))
    }

    @Test fun missionsAreGroupedByGiver() {
        val group = cannon.missionGroups.first()
        assertEquals("Headhunters", group.giver)
        val reps = group.missions.map { it.minimumReputation ?: 0.0 }
        assertEquals(reps.sorted(), reps)
        assertTrue(group.missions.all { it.systems.isNotEmpty() })
    }

    @Test fun placesAreOrderedByBestYieldAndHintAtOtherIngredients() {
        val iron = index.ore("Iron")!!.places
        assertTrue(iron.zipWithNext().all { (a, b) -> (a.bestMax ?: 0.0) >= (b.bestMax ?: 0.0) })
        assertEquals("Pyro V-c (Adir)", iron.first().location)
        assertEquals(listOf("Riccite"), index.alsoHere(cannon, "Iron", "Pyro::Akiro Cluster"))
        assertEquals(emptyList<String>(), index.alsoHere(cannon, "Iron", "Stanton::Lyria"))
    }

    @Test fun admixturesNameTheirRock() {
        val akiro = index.page("Pyro::Akiro Cluster")!!.ores.associateBy { it.name }
        val heph = akiro.getValue("Hephaestanite").rocks.single()
        assertEquals(Triple("Silicon", 4.0, 10.0), Triple(heph.rock, heph.min, heph.max))
        assertEquals("Riccite", akiro.getValue("Laranite").rocks.single().rock)
        val copper = akiro.getValue("Copper").rocks.first()
        assertEquals(5.7, copper.hqMin!!, 1e-9)
        assertEquals(90.0, copper.max!!, 1e-9)
    }

    @Test fun searchAndCategories() {
        assertEquals(BpIndex.ALL, index.categories.first())
        assertTrue(index.search("greatsword").any { it.id == cannon.id })
        assertTrue(index.search("", "Ship weapon").all { it.category == "Ship weapon" })
        assertTrue(index.search("riccite titanium").any { it.id == cannon.id })
    }

    @Test fun formattingMatchesThePc() {
        assertEquals(listOf("0.64", "4", "44", "9.7", "0.005", "0"), listOf(0.64, 4.0, 44.0, 9.7, 0.005, -0.0).map(BpFormat::number))
        assertEquals("44–100%", BpFormat.percentRange(44.0, 100.0))
        assertEquals("5%", BpFormat.percentRange(5.0, 5.0))
        assertEquals(listOf("+95%", "−40%", "0%"), listOf(0.95, -0.4, 0.0).map(BpFormat::signedPercent))
        assertEquals("Veteran · rep 15000 · Sample", BpFormat.missionLine(BpMission("Hard", "Veteran", 15000.0, 1.0, listOf("Sample"))))
        assertEquals("Applicant · Other, Sample · 50% chance", BpFormat.missionLine(BpMission("Easy", "Applicant", 0.0, 0.5, listOf("Other", "Sample"))))
    }

    @Test fun backStackSurvivesAsText() {
        val stack = listOf(BpPage.Resource("Torite"), BpPage.ReferencePlace("Pyro::Akiro Cluster"), BpPage.Blueprint("b"), BpPage.Ore("b", "Iron"), BpPage.Location("b", "Iron", "Pyro::Akiro Cluster"))
        assertEquals(stack, BpPage.decodeStack(BpPage.encodeStack(stack)))
        assertEquals(emptyList<BpPage>(), BpPage.decodeStack(""))
    }

    @Test fun screenshotRequestOpensThePlaceWithOtherIngredients() {
        val pages = shotStack(index, BlueprintShot("10-Series Greatsword", null, "first"))
        val location = pages.last() as BpPage.Location
        assertTrue(index.alsoHere(cannon, location.ore, location.locationId).isNotEmpty())
    }

    @org.junit.Test fun referenceSearchFiltersTheMatchingMethodAndFindsLocations() {
        assertEquals("Torite", index.oreName(" TORITE (Ore)"))
        assertEquals(null, index.oreName("Salvage"))
        assertTrue(index.referenceOres("torite", "ship").any { it.name == "Torite" })
        assertTrue(index.referencePlaces("akiro hephaestanite", "ship").any { it.id == "Pyro::Akiro Cluster" })
        assertTrue(index.referencePlaces("akiro hephaestanite", "hand").isEmpty())
        assertTrue(index.referenceOres("not a real ore", BpIndex.ALL).isEmpty())
    }

    @org.junit.Test fun materialUsesAreExactAndIncludeUnmineableMaterials() {
        val name = index.materialNames.first { index.ore(it) == null }
        assertTrue(index.uses(name).isNotEmpty())
        assertTrue(index.uses(name).all { bp -> bp.materials.any { it.name == name } })
        assertTrue(index.uses("not a real material").isEmpty())
        assertTrue(index.uses("Iron").any { it.name == "10-Series Greatsword Cannon" })
    }

    @org.junit.Test fun qualityInterpolatesClampsAndAddsDeltas() {
        val slot = BpQualitySlot("Frame", 0, listOf(
            BpModifier("damage", "Damage", 0, 500, 0.8, 1.0),
            BpModifier("damage", "Damage", 500, 1000, 1.0, 1.4)))
        val expected = listOf(0.8, 0.8, 0.9, 1.0, 1.2, 1.4, 1.4)
        listOf(-1, 0, 250, 500, 750, 1000, 1100).forEachIndexed { i, q ->
            assertEquals(expected[i], BpQuality.slotEffects(slot, q)["damage"]!!.value, 0.00001)
        }
        assertEquals(1.2, BpQuality.slotEffects(slot.copy(minimumQuality = 750), 0)["damage"]!!.value, 0.00001)
        assertEquals(1.4, BpQuality.effects(listOf(slot, slot), listOf(750, 750)).first().value, 0.00001)
        val additive = BpQualitySlot("Pips", 0, listOf(BpModifier("power", "Power", 0, 1000, 0.0, 3.0, true)))
        assertEquals(2.0, BpQuality.effects(listOf(additive, additive), listOf(250, 250)).first().value, 0.00001)
    }

    @org.junit.Test fun shippedQualityProfilesMatchScmdb() {
        val arms = index.blueprints.first { it.name == "Aves Arms" }
        val effects = BpQuality.effects(index.slots(arms), listOf(1000, 1000, 1000)).associateBy { it.name }
        assertEquals(1.1, effects["Damage Mitigation"]!!.value, 0.00001)
        assertEquals(1.2, effects["Max Temp"]!!.value, 0.00001)
        assertEquals("×1.200 · +20.00%", effects["Max Temp"]!!.text)
        val bp = index.blueprints.first { it.name == "Metamaterial Test #146" }
        assertEquals(listOf(700, 700), index.slots(bp).map { it.minimumQuality })
        assertTrue(index.blueprints.all { index.slots(it).size == it.materials.map { it.slot }.distinct().size })
    }

    @org.junit.Test fun channelFiltersApplyToEveryDetailRock() {
        listOf("live", "ptu").forEach { channel ->
            val data = BpIndex.parse(java.io.File(System.getProperty("scsig.shared"), "scmdb/$channel/blueprints.json").readText())
            assertEquals(channel, data.channel)        // the folder's identity: what the app loaded
            // Since 19.12 the LIVE folder holds the nearest set, PTU 5.0.0 (no LIVE 5.0 set in the mirror yet):
            // its label channel comes from dataChannel, the same value the manifest records.
            val manifest = kotlinx.serialization.json.Json.parseToJsonElement(
                java.io.File(System.getProperty("scsig.shared"), "scmdb/$channel/manifest.json").readText()).jsonObject
            assertEquals(manifest["dataChannel"]?.jsonPrimitive?.content, data.dataChannel)
            val f = OreFilters(system = "Stanton", locationType = "moon", method = "ship", rarity = "rare", chance = 1.0, content = 1.0, refinery = true)
            val pages = data.filteredPages(f = f)
            assertTrue(pages.isNotEmpty())
            pages.forEach { p ->
                assertEquals("Stanton", p.system); assertEquals("moon", p.locationType); assertTrue(p.refineries.isNotEmpty())
                p.ores.forEach { o -> assertEquals("rare", o.rarity); assertTrue(o.rocks.all { it.method == "ship" && it.share!! >= 1 && it.min!! >= 1 }) }
            }
            data.filteredOres(f = f).forEach { o -> assertEquals(pages.filter { p -> p.ores.any { it.name == o.name } }.map { it.id }.toSet(), o.places.map { it.locationId }.toSet()) }
            assertTrue(data.filteredOres("Pyro", f).isEmpty())
            assertTrue(data.filteredOres(f = OreFilters(system = "missing")).isEmpty())
            assertEquals(data.ores.size, data.filteredOres().size)
            assertTrue(data.ores.values.any { it.qualityBands.isNotEmpty() })
            assertTrue(data.locationPages.any { p -> p.ores.any { o -> o.rocks.any { it.rareGroup } } })
            listOf("name", "chance", "content", "rarity", "places").forEach { sort ->
                val filter = OreFilters(sort = sort)
                val scores = data.filteredPages(f = filter).map { p -> filter.score(p.ores.flatMap { it.rocks }, p.ores.maxByOrNull { rarityOrder.indexOf(it.rarity) }?.rarity, p.ores.size) }
                assertEquals(scores.sortedDescending(), scores)
            }
        }
        assertEquals("live", dataChannel(null)); assertEquals("ptu", dataChannel("PTU"))
    }
    @org.junit.Test fun thresholdsCannotUseDifferentRocks() {
        val o = BpLocationOre("sample", rocks = listOf(BpRock("a", "ship", min = 1.0, share = 90.0), BpRock("b", "ship", min = 90.0, share = 1.0)))
        assertTrue(OreFilters(chance = 50.0, content = 50.0).rocks(o).isEmpty())
    }
}
