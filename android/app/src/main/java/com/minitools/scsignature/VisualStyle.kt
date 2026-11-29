package com.minitools.scsignature

/**
 * Geometry and surface treatment of the dashboard. Manufacturer themes remain a separate layer:
 * telemetry still supplies the ship colour and logo regardless of the selected visual style.
 */
data class VisualStyle(
    val id: String,
    val cornerKind: String,
    val cornerSize: Float,
    val marker: String,
    val paddingH: Float,
    val paddingV: Float,
    val tracking: Float,
    val segmentSlant: Float,
)

object VisualStyles {
    const val FLIGHT = "flight"
    const val TACTICAL = "tactical"
    const val INDUSTRIAL = "industrial"
    const val GLASS = "glass"
    const val MANUFACTURER = "manufacturer"

    val all = listOf(
        VisualStyle(FLIGHT, "rounded", 14f, "rail", 18f, 12f, 0f, 0.35f),
        VisualStyle(TACTICAL, "sharp", 0f, "bracket", 16f, 12f, 0.45f, 0f),
        VisualStyle(INDUSTRIAL, "chamfer", 12f, "block", 17f, 13f, 0.2f, 0.55f),
        VisualStyle(GLASS, "rounded", 18f, "dash", 20f, 15f, 0.75f, 0f),
        VisualStyle(MANUFACTURER, "manufacturer", 8f, "rail", 18f, 14f, 0f, 0.35f),
    )
    val ids = all.map { it.id }

    fun get(id: String?): VisualStyle = all.firstOrNull { it.id == id } ?: all.first()
}

enum class InstrumentLayout(val label: Int) {
    Ribbons(R.string.layout_ribbons), Dials(R.string.layout_dials), Dense(R.string.layout_dense)
}

val LocalInstrumentLayout = androidx.compose.runtime.staticCompositionLocalOf { InstrumentLayout.Ribbons }
