package com.minitools.scsignature

import kotlinx.serialization.Serializable

/** One entry of shared/themes.json (the same file the iOS app and the web page read). */
@Serializable
data class ThemeSpec(
    val id: String = "default",
    val name: String = "Default",
    val mood: String = "",
    val aliases: List<String> = emptyList(),
    val classPrefixes: List<String> = emptyList(),
    val bg: String = "#101214",
    val panel: String = "#171A1D",
    val line: String = "#2C3136",
    val text: String = "#ECECEC",
    val dim: String = "#8D949B",
    val accent: String = "#A9C7E3",
    val caution: String = "#F2C14E",
    val alert: String = "#FF6B5E",
    val corner: CornerSpec = CornerSpec(),
    val lineWidth: Double = 1.0,
    val spacing: Double = 14.0,
    val design: String = "default",
    val width: String = "standard",
    val weight: String = "semibold",
    val uppercase: Boolean = true,
    val tracking: Double = 1.2,
    val font: String? = null,
    val slant: Double = 0.0,
    val segmented: Boolean = false,
    val chevrons: Boolean = false,
    val glow: Boolean = false,
    val verified: Boolean = false,
)

@Serializable
data class CornerSpec(val kind: String = "rounded", val size: Double = 8.0)

@Serializable
data class ThemeFile(val version: Int = 1, val themes: List<ThemeSpec> = emptyList())

object Themes {
    fun parse(text: String): List<ThemeSpec> =
        Wire.json.decodeFromString(ThemeFile.serializer(), text).themes.ifEmpty { listOf(ThemeSpec()) }

    /** Theme for a vehicle: the PC's theme id, then manufacturer text, then class-name prefix; else the first (default). */
    fun forVehicle(all: List<ThemeSpec>, themeId: String?, manufacturer: String?, className: String?): ThemeSpec {
        if (themeId != null) all.firstOrNull { it.id == themeId }?.let { return it }
        val m = (manufacturer ?: "").lowercase()
        if (m.isNotEmpty()) all.firstOrNull { t -> t.aliases.any { m.contains(it) } }?.let { return it }
        val c = (className ?: "").uppercase()
        if (c.isNotEmpty()) all.firstOrNull { t -> t.classPrefixes.any { c.startsWith(it) } }?.let { return it }
        return all.first()
    }
}
