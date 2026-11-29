package com.minitools.scsignature

enum class CautionSeverity { Minor, Major }
enum class CautionLevel { Weak, Medium, Strong }
enum class CautionPattern { Zebra, SolidCorners }

data class CautionPresentation(
    val severity: CautionSeverity,
    val annunciator: String,
    val annunciators: List<String>,
    val striped: Boolean,
    val flashes: Boolean,
    val level: CautionLevel,
    val lineWidthPx: Float,
    val mainColor: String,
    val pattern: CautionPattern,
    val labelSp: Float = 34f,
)

/** Pure annunciator-to-frame decision model; UI and unit tests use the same function. */
object MasterCautionModel {
    private val priority = listOf("prox", "misl", "shld", "hit")

    private fun result(severity: CautionSeverity, level: CautionLevel, keys: List<String>, flashes: Boolean) = CautionPresentation(
        severity = severity,
        annunciator = keys.first(),
        annunciators = keys,
        striped = "misl" in keys,
        flashes = flashes,
        level = level,
        lineWidthPx = when (level) {
            CautionLevel.Weak -> 2f
            CautionLevel.Medium -> 3f
            CautionLevel.Strong -> 4f
        },
        mainColor = if (level == CautionLevel.Weak) "#F2C14E" else "#EA1F1A",
        pattern = if ("misl" in keys) CautionPattern.Zebra else CautionPattern.SolidCorners,
    )

    fun presentation(annunciators: Map<String, String>?): CautionPresentation? {
        annunciators ?: return null
        val levels = listOf(
            Triple("MAJOR_FLASHING", CautionSeverity.Major, CautionLevel.Strong),
            Triple("MAJOR_ON", CautionSeverity.Major, CautionLevel.Medium),
            Triple("MINOR_FLASHING", CautionSeverity.Minor, CautionLevel.Weak),
            Triple("MINOR_ON", CautionSeverity.Minor, CautionLevel.Weak),
        )
        levels.forEach { (state, severity, level) ->
            // Some ships report SHLD MINOR throughout normal flight; red MAJOR stays enabled by default.
            val keys = priority.filter { annunciators[it] == state && !(it == "shld" && state.startsWith("MINOR_")) }
            if (keys.isNotEmpty()) {
                return result(severity, level, keys, state.endsWith("_FLASHING"))
            }
        }
        return null
    }
}
