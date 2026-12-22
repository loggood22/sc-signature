package com.minitools.scsignature

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.hasText
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

/** Checks the same actual lazy-list builder as BlueprintsScreen, including the planner. */
class BlueprintDetailTest {
    @get:Rule val compose = createComposeRule()

    @Test fun greatswordKeepsEveryIngredientAndContract() = checkDetail("10-Series Greatsword Cannon", 12)
    @Test fun avesArmsKeepsEveryIngredientAndContract() = checkDetail("Aves Arms", 7)

    private fun checkDetail(name: String, contracts: Int) {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val index = BpIndex.parse(context.assets.open("scmdb/ptu/blueprints.json").bufferedReader().use { it.readText() })
        val bp = index.blueprints.first { it.name == name }
        assertEquals(3, bp.materials.size)
        assertEquals(contracts, bp.missionGroups.sumOf { it.missions.size })
        compose.setContent {
            LazyColumn(Modifier.fillMaxSize().testTag("detail")) {
                blueprintPage(index, bp, {}, {})
            }
        }
        val expected = bp.materials.map { it.name } + bp.missionGroups.flatMap { group ->
            listOf(group.giver) + group.missions.map { it.name ?: "—" }
        }
        for (text in expected) {
            compose.onNodeWithTag("detail").performScrollToNode(hasText(text))
            compose.onNodeWithText(text).assertIsDisplayed()
        }
    }
}
