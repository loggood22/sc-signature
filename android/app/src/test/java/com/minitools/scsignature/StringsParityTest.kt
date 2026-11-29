package com.minitools.scsignature

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * English (res/values) and Russian (res/values-ru) interface strings: the same keys on both sides, no empty
 * value, the same format arguments, and the Russian plurals have the forms Russian needs.
 * A missing Russian key would silently show English; a missing argument would crash getString().
 */
class StringsParityTest {
    private val res = listOf(File("src/main/res"), File("app/src/main/res")).firstOrNull { it.isDirectory }
        ?: error("res folder not found from ${File(".").absolutePath}")

    private data class Entry(val values: List<String>, val translatable: Boolean, val plural: Map<String, String>?)

    private fun parse(folder: String): Map<String, Entry> {
        val file = File(res, "$folder/strings.xml")
        assertTrue("$file exists", file.isFile)
        val doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(file)
        val root = doc.documentElement
        val out = LinkedHashMap<String, Entry>()
        val nodes = root.childNodes
        for (i in 0 until nodes.length) {
            val e = nodes.item(i) as? Element ?: continue
            val name = e.getAttribute("name")
            assertTrue("$folder: element without a name", name.isNotEmpty())
            assertTrue("$folder: duplicate key $name", name !in out)
            val translatable = e.getAttribute("translatable") != "false"
            when (e.tagName) {
                "string" -> out[name] = Entry(listOf(e.textContent), translatable, null)
                "plurals" -> {
                    val items = e.getElementsByTagName("item")
                    val map = LinkedHashMap<String, String>()
                    for (k in 0 until items.length) {
                        val it = items.item(k) as Element
                        map[it.getAttribute("quantity")] = it.textContent
                    }
                    out[name] = Entry(map.values.toList(), translatable, map)
                }
                else -> error("$folder: unexpected <${e.tagName}> $name")
            }
        }
        return out
    }

    private val formatArg = Regex("%(\\d+\\$)?[sdf]")
    private fun args(s: String) = formatArg.findAll(s).map { it.value }.toSortedSet()

    @Test
    fun englishAndRussianHaveTheSameKeys() {
        val en = parse("values")
        val ru = parse("values-ru")
        val enKeys = en.filterValues { it.translatable }.keys
        val missing = enKeys - ru.keys
        val extra = ru.keys - enKeys
        assertTrue("missing in values-ru: $missing", missing.isEmpty())
        assertTrue("only in values-ru (or marked translatable=false in values): $extra", extra.isEmpty())
        assertTrue("there are strings at all", enKeys.size > 100)
    }

    @Test
    fun noEmptyValues() {
        for ((folder, map) in listOf("values" to parse("values"), "values-ru" to parse("values-ru"))) {
            for ((k, e) in map) {
                assertTrue("$folder/$k has no value", e.values.isNotEmpty())
                e.values.forEach { v -> assertTrue("$folder/$k is empty", v.isNotBlank()) }
            }
        }
    }

    @Test
    fun formatArgumentsMatch() {
        val en = parse("values")
        val ru = parse("values-ru")
        for ((k, ruEntry) in ru) {
            val want = en.getValue(k).values.flatMap { args(it) }.toSortedSet()
            ruEntry.values.forEach { v -> assertEquals("format arguments of $k: \"$v\"", want, args(v)) }
        }
    }

    @Test
    fun russianPluralsHaveAllForms() {
        val ru = parse("values-ru")
        ru.filterValues { it.plural != null }.forEach { (k, e) ->
            assertTrue("values-ru plurals $k needs one/few/many/other: ${e.plural!!.keys}",
                e.plural.keys.containsAll(listOf("one", "few", "many", "other")))
        }
    }

    @Test
    fun languageChoice() {
        assertEquals("en", Lang.pick("auto", "ru"))
        assertEquals("en", Lang.pick("auto", "de"))
        assertEquals("en", Lang.pick("auto", "en"))
        assertEquals("en", Lang.pick(Lang.EN, "ru"))
        assertEquals("ru", Lang.pick(Lang.RU, "en"))
        assertEquals("en", Lang.pick("something old", "de"))
    }
}
