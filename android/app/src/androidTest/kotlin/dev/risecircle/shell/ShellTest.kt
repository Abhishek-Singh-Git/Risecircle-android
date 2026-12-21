package dev.risecircle.shell

import android.content.pm.ActivityInfo
import android.content.res.Configuration
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.test.ext.junit.runners.AndroidJUnit4
import dev.risecircle.shell.core.ui.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ShellTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    private fun click(tag: String) {
        ui.onNodeWithTag(tag).performScrollTo().assertIsDisplayed().performClick()
    }

    @Test fun recreationSeparatesAllThreeStateLifetimes() {
        click("open_lab")
        ui.onNodeWithTag("draft").performTextInput("Mint")
        ui.onNodeWithTag("draft").performImeAction()
        click("temporary")
        click("saved")
        ui.onNodeWithTag("temporary").assertTextEquals("Temporary count: 1")
        ui.activityRule.scenario.recreate()
        ui.waitForIdle()
        ui.onNodeWithTag("draft").assertTextContains("Mint")
        ui.onNodeWithTag("temporary").assertTextEquals("Temporary count: 0")
        ui.onNodeWithTag("saved").assertTextEquals("Saved count: 1")
        ui.onNodeWithTag("starts").assertTextEquals("Checks started: 1")
    }

    @Test fun rotationRetainsDraft() {
        click("open_lab")
        ui.onNodeWithTag("draft").performTextInput("Rotate")
        val before = ui.activity.resources.configuration.orientation
        ui.activityRule.scenario.onActivity {
            it.requestedOrientation = if (before == Configuration.ORIENTATION_PORTRAIT)
                ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE else ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        }
        ui.waitUntil(10_000) { ui.activity.resources.configuration.orientation != before }
        ui.onNodeWithTag("draft").assertTextContains("Rotate")
        ui.onNodeWithTag("starts").assertTextEquals("Checks started: 1")
    }

    @Test fun backStackAndKeyedRetry() {
        click("open_lab")
        click("temporary")
        click("temporary")
        ui.onNodeWithTag("starts").assertTextEquals("Checks started: 1")
        click("retry")
        ui.onNodeWithTag("starts").assertTextEquals("Checks started: 2")
        click("details")
        ui.onNodeWithText("Device diagnostics").assertIsDisplayed()
        ui.activityRule.scenario.onActivity { it.onBackPressedDispatcher.onBackPressed() }
        ui.onNodeWithTag("starts").assertTextEquals("Checks started: 2")
        ui.onNodeWithText("Device diagnostics").assertDoesNotExist()
    }

    @Test fun keyedObserverCleansUp() {
        val key = mutableIntStateOf(0)
        val show = mutableStateOf(true)
        val calls = mutableListOf<Int>()
        lateinit var registry: LifecycleRegistry
        ui.activityRule.scenario.onActivity { activity ->
            val owner = object : LifecycleOwner {
                override val lifecycle = LifecycleRegistry(this)
            }
            registry = owner.lifecycle
            registry.currentState = Lifecycle.State.STARTED
            activity.setContent {
                if (show.value) CheckEffect(owner.lifecycle, key.intValue) { calls.add(it) }
            }
        }
        ui.runOnIdle {
            assertEquals(listOf(0), calls)
            key.intValue = 1
        }
        ui.runOnIdle {
            assertEquals(listOf(0, 1), calls)
            assertEquals(1, registry.observerCount)
            show.value = false
        }
        ui.runOnIdle { assertEquals(0, registry.observerCount) }
    }

    @Test fun largeTextAndAccessibleRecovery() {
        val state = mutableStateOf(LabState(""))
        var retried = false
        ui.activityRule.scenario.onActivity { activity ->
            activity.setContent {
                val density = LocalDensity.current.density
                CompositionLocalProvider(LocalDensity provides Density(density, 2f)) {
                    MaterialTheme {
                        LabScreen(state.value, { retried = it == LabAction.Retry }, {})
                    }
                }
            }
        }
        ui.onNodeWithTag("status").performScrollTo().assertIsDisplayed()
            .assert(SemanticsMatcher.expectValue(SemanticsProperties.LiveRegion, LiveRegionMode.Polite))
        ui.onNodeWithTag("retry").assertIsNotEnabled()
        ui.runOnIdle { state.value = LabState("", check = CheckState.Error) }
        ui.onNodeWithTag("status").performScrollTo().assertIsDisplayed()
            .assert(SemanticsMatcher.keyIsDefined(SemanticsProperties.Error))
        ui.onNodeWithTag("retry").performScrollTo().assertIsEnabled()
            .assertHeightIsAtLeast(48.dp).assertHasClickAction().performClick()
        ui.runOnIdle { assertTrue(retried) }
    }

    @Test fun interactionDoesNotBlockMainThread() {
        val counter = ui.activity.mainThreadViolations
        ui.runOnIdle { counter.set(0) }
        click("open_lab")
        click("retry")
        click("saved")
        ui.waitForIdle()
        ui.runOnIdle { assertEquals(0, counter.get()) }
    }
}
