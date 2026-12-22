package com.minitools.scsignature

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

class MiningMathTest {
    @Test fun sharedPythonVectorsMatchMobileFormula() {
        val shared = System.getProperty("scsig.shared")
        val root = Json.parseToJsonElement(File(shared, "scmdb/live/mining_solver_vectors.json").readText()).jsonObject
        root["cases"]!!.jsonArray.forEach { raw ->
            val row = raw.jsonObject
            val answer = miningAnswer(row["power"]!!.jsonPrimitive.content.toDouble(), row["resistanceFactor"]!!.jsonPrimitive.content.toDouble(),
                row["mass"]!!.jsonPrimitive.content.toDouble(), row["resistancePct"]!!.jsonPrimitive.content.toDouble())
            assertEquals(row["possible"]!!.jsonPrimitive.content.toBoolean(), answer.possible)
            assertEquals(row["powerNeeded"]!!.jsonPrimitive.content.toDouble(), answer.powerNeeded!!, 0.01)
            assertEquals(row["effectiveResistancePct"]!!.jsonPrimitive.content.toDouble(), answer.effectiveResistancePct!!, 0.01)
        }
    }
}
