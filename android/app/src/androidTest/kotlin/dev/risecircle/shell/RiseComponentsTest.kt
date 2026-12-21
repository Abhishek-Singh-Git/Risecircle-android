package dev.risecircle.shell

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.ui.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test

class RiseComponentsTest {
    @get:Rule val rule = createComposeRule()

    @Test fun denialDropsPrivateContentBeforeAnimationFinishes() {
        var outcome by mutableStateOf<Outcome<String>?>(Outcome.Received("Private example"))
        var recoveries = 0
        rule.setContent {
            RiseTheme {
                AnimatedStateHost(outcome, { it.isBlank() }, "Nothing here", "Go back",
                    { recoveries++ }, authorizedStale = "Permitted snapshot") { Text(it) }
            }
        }
        rule.onNodeWithText("Private example").assertIsDisplayed()
        rule.runOnIdle { outcome = Outcome.Unavailable() }
        rule.onNodeWithText("Private example").assertDoesNotExist()
        rule.onNodeWithText("Permitted snapshot").assertIsDisplayed()
        rule.mainClock.autoAdvance = false
        rule.runOnIdle { outcome = Outcome.Denied(403, Problem.FORBIDDEN) }
        rule.mainClock.advanceTimeByFrame()
        rule.onNodeWithText("Private example").assertDoesNotExist()
        rule.onNodeWithText("Permitted snapshot").assertDoesNotExist()
        rule.mainClock.autoAdvance = true
        rule.onNodeWithText("Go back").assertHeightIsAtLeast(48.dp).performClick()
        rule.runOnIdle { assertEquals(1, recoveries) }
    }

    @Test fun earlyReleaseCancelsAndLongHoldFiresOnlyOnce() {
        var count = 0
        rule.setContent {
            RiseTheme { HoldToCompleteButton("Finish", { count++ }) }
        }
        val hold = rule.onNodeWithTag("hold_surface")
        hold.performTouchInput { click() }
        rule.runOnIdle { assertEquals(0, count) }
        rule.mainClock.autoAdvance = false
        hold.performTouchInput { down(center) }
        rule.mainClock.advanceTimeBy(RiseMotion.HoldMs * 2 + 200)
        hold.performTouchInput { up() }
        rule.mainClock.autoAdvance = true
        rule.runOnIdle { assertEquals(1, count) }
    }

    @Test fun reducedMotionOffersButtonsAndSwipeCancellation() {
        var count = 0
        rule.setContent {
            RiseTheme(dark = true, reduceMotion = true) {
                Column(Modifier.fillMaxWidth()) {
                    HoldToCompleteButton("Finish", { count++ })
                    SwipeToConfirm("Confirm", { count++ })
                }
            }
        }
        val track = rule.onNodeWithTag("swipe_surface")
        track.performTouchInput { swipe(centerLeft, center) }
        rule.runOnIdle { assertEquals(0, count) }
        track.performTouchInput { swipe(centerLeft, centerRight) }
        rule.runOnIdle { assertEquals(1, count) }
        listOf("Finish", "Confirm").forEach {
            rule.onNodeWithText(it).assertHeightIsAtLeast(48.dp).assertHasClickAction().performClick()
        }
        rule.runOnIdle { assertEquals(3, count) }
    }

    @Test fun expandedSurfaceAndSheetHaveExplicitExits() {
        var open by mutableStateOf(false)
        var expanded by mutableStateOf(false)
        rule.setContent {
            RiseTheme(reduceMotion = true) {
                ExpandableCard("Practice", expanded, { expanded = !expanded }) {
                    InteractiveProgress("Show details", .5f) { open = true }
                }
                AnchoredSheet(open, "Details", { open = false }) { Text("Explanation") }
            }
        }
        rule.onNodeWithText("Practice").performClick()
        rule.onNodeWithText("Show details").performClick()
        rule.onNodeWithText("Explanation").assertIsDisplayed()
        rule.onNodeWithText("Close").performClick()
        rule.onNodeWithText("Explanation").assertDoesNotExist()
        rule.onNodeWithText("Practice").performClick()
        rule.onNodeWithText("Show details").assertDoesNotExist()
    }

    @Test fun paletteGuardsBodyAndActionContrast() {
        for (night in listOf(false, true)) {
            val brand = risePalette(night)
            val wallpaper = brand.copy(primary = if (night) Color.Black else Color.White)
            for (colors in listOf(brand, risePalette(night, wallpaper))) {
                assertTrue(contrast(colors.onBackground, colors.background) >= 4.5f)
                assertTrue(contrast(colors.onSurfaceVariant, colors.background) >= 4.5f)
                assertTrue(contrast(colors.onPrimary, colors.primary) >= 4.5f)
                assertTrue(contrast(colors.onPrimaryContainer, colors.primaryContainer) >= 4.5f)
            }
        }
    }
}
