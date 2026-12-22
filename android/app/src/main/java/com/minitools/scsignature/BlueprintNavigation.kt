package com.minitools.scsignature

/** One page of the chain, kept as text so the back stack survives rotation and tab switches. */
internal sealed class BpPage {
    data object List : BpPage()
    data class Resource(val name: String) : BpPage()
    data class ReferencePlace(val locationId: String) : BpPage()
    data class Blueprint(val id: String) : BpPage()
    data class Ore(val id: String, val ore: String) : BpPage()
    data class Location(val id: String, val ore: String, val locationId: String) : BpPage()

    fun encode(): String = when (this) {
        List -> "list"
        is Resource -> "resource$SEP$name"
        is ReferencePlace -> "place$SEP$locationId"
        is Blueprint -> "bp$SEP$id"
        is Ore -> "ore$SEP$id$SEP$ore"
        is Location -> "loc$SEP$id$SEP$ore$SEP$locationId"
    }

    companion object {
        private const val SEP = '\u0001'
        private const val STACK = '\u0002'
        fun decode(text: String): BpPage {
            val p = text.split(SEP)
            return when (p[0]) {
                "resource" -> Resource(p[1])
                "place" -> ReferencePlace(p[1])
                "bp" -> Blueprint(p[1])
                "ore" -> Ore(p[1], p[2])
                "loc" -> Location(p[1], p[2], p[3])
                else -> List
            }
        }
        fun decodeStack(text: String): kotlin.collections.List<BpPage> = if (text.isEmpty()) emptyList() else text.split(STACK).map(::decode)
        fun encodeStack(stack: kotlin.collections.List<BpPage>): String = stack.joinToString(STACK.toString()) { it.encode() }
    }
}

/** -bpOpen style launch extras for screenshots; consumed once. */
internal data class BlueprintShot(val blueprint: String, val ore: String?, val location: String?)
internal object BlueprintShotRequest { @Volatile var current: BlueprintShot? = null }


/** Screenshot runs: blueprint page, then (optionally) an ore and a place where other ingredients occur too. */
internal fun shotStack(data: BpIndex, request: BlueprintShot): List<BpPage> {
    val bp = data.blueprints.firstOrNull { it.name.contains(request.blueprint, ignoreCase = true) } ?: return emptyList()
    val pages = mutableListOf<BpPage>(BpPage.Blueprint(bp.id))
    if (request.ore == null && request.location == null) return pages
    val ore = request.ore ?: bp.ores.firstOrNull { o -> data.ore(o)?.places?.any { data.alsoHere(bp, o, it.locationId).isNotEmpty() } == true }
        ?: return pages
    pages += BpPage.Ore(bp.id, ore)
    val location = when (request.location) {
        null -> null
        "first" -> data.ore(ore)?.places?.firstOrNull { data.alsoHere(bp, ore, it.locationId).isNotEmpty() }?.locationId
        else -> request.location
    }
    location?.let { pages += BpPage.Location(bp.id, ore, it) }
    return pages
}


/** Explicit debug launch requests; never persisted in preferences. */
internal data class LibraryShot(val mode: String, val ore: String? = null, val place: String? = null,
    val material: String? = null, val byPlace: Boolean = false, val method: String = BpIndex.ALL)
internal object LibraryShotRequest { @Volatile var current: LibraryShot? = null }
