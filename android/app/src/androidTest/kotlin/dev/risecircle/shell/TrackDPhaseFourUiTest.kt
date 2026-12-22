package dev.risecircle.shell

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.core.ui.RiseTheme
import dev.risecircle.shell.core.ui.contrast
import dev.risecircle.shell.core.ui.landscapeBody
import dev.risecircle.shell.core.ui.landscapeCaption
import dev.risecircle.shell.core.ui.landscapeInk
import dev.risecircle.shell.core.ui.risePalette
import dev.risecircle.shell.feature.profile.deletion.DeletionImpactDto
import dev.risecircle.shell.feature.profile.deletion.DeletionReceiptDto
import dev.risecircle.shell.feature.profile.deletion.DeletionScreen
import dev.risecircle.shell.feature.profile.deletion.DeletionUiState
import dev.risecircle.shell.feature.profile.deletion.OwnedCircleBlockerDto
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class TrackDPhaseFourUiTest {
    @get:Rule val ui = createComposeRule()
    private val eligible = DeletionImpactDto(true, emptyList())
    private val receipt = DeletionReceiptDto("receipt", "synthetic-code", "pending",
        expiresAt = "2027-01-01T00:00:00Z")
    private val announced = SemanticsMatcher.expectValue(SemanticsProperties.LiveRegion, LiveRegionMode.Polite)
    private val heading = SemanticsMatcher.keyIsDefined(SemanticsProperties.Heading)

    private fun render(dark: Boolean = false, content: @Composable () -> Unit) {
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, 2f)) {
                RiseTheme(dark = dark, dynamicColor = false, reduceMotion = true, content = content)
            }
        }
    }

    @Composable
    private fun Screen(
        state: DeletionUiState,
        retry: () -> Unit = {}, manage: (String) -> Unit = {},
        password: (String) -> Unit = {}, confirm: (Boolean) -> Unit = {},
        submit: () -> Unit = {}, check: () -> Unit = {}, done: () -> Unit = {}
    ) {
        DeletionScreen(state, retry, manage, password, confirm, submit, check, done, {})
    }

    @Test fun failedImpactAnnouncesRecoveryAndNeverShowsOldForm() {
        var state by mutableStateOf(DeletionUiState(loadingImpact = true, impact = eligible))
        var retries = 0
        render { Screen(state, retry = { retries++ }) }
        ui.onNodeWithTag("deletion_busy").assert(announced)
        ui.onNodeWithTag("deletion_password").assertDoesNotExist()
        ui.runOnIdle { state = DeletionUiState(error = "Reconnect to check your account.") }
        ui.onNodeWithTag("deletion_error").assert(announced)
            .assert(SemanticsMatcher.keyIsDefined(SemanticsProperties.Error))
        ui.onNodeWithTag("deletion_retry_impact").performScrollTo().assertHeightIsAtLeast(48.dp).performClick()
        ui.onNodeWithTag("deletion_submit").assertDoesNotExist()
        ui.runOnIdle { assertEquals(1, retries) }
    }

    @Test fun longCircleNameKeepsItsOwnActionAndBlocksDeletion() {
        val name = "Saturday morning reading and walking group"
        val blockers = listOf(OwnedCircleBlockerDto("first", "Club", 2), OwnedCircleBlockerDto("last", name, 1))
        var opened = ""
        render(dark = true) {
            Screen(DeletionUiState(impact = DeletionImpactDto(false, blockers)), manage = { opened = it })
        }
        ui.onNodeWithText("Transfer or disband these circles first").assert(heading)
        ui.onNodeWithTag("blocker_circle_last").performScrollTo().assertIsDisplayed()
            .assertTextEquals("Manage $name").assertHeightIsAtLeast(48.dp).performClick()
        ui.runOnIdle { assertEquals("last", opened) }
        ui.onNodeWithTag("deletion_submit").performScrollTo().assertIsNotEnabled()
        ui.onNodeWithTag("deletion_password").assertDoesNotExist()
    }

    @Test fun keyboardDoneNeverDeletesAndCheckboxHasOneAccessibleAction() {
        var state by mutableStateOf(DeletionUiState(impact = eligible))
        var posts = 0
        render {
            Screen(state, password = { state = state.copy(password = it) },
                confirm = { state = state.copy(confirmedIrreversible = it) },
                submit = { posts++; state = DeletionUiState(submitting = true) })
        }
        ui.onNodeWithText("Delete account").assert(heading)
        val submit = ui.onNodeWithTag("deletion_submit")
        val box = ui.onNodeWithTag("deletion_confirm_checkbox")
        val field = ui.onNodeWithTag("deletion_password")
        field.performScrollTo().assert(SemanticsMatcher.keyIsDefined(SemanticsProperties.Password))
            .performTextInput("sample")
        field.performImeAction()
        submit.assertIsNotEnabled()
        box.performScrollTo().assertHeightIsAtLeast(48.dp)
            .assert(SemanticsMatcher.expectValue(SemanticsProperties.Role, Role.Checkbox))
            .assertIsOff().performClick().assertIsOn()
        ui.runOnIdle { assertEquals(0, posts) }
        submit.performScrollTo().assertHeightIsAtLeast(48.dp).assertIsEnabled().performClick()
        ui.onNodeWithTag("deletion_busy").assert(announced)
        submit.assertDoesNotExist()
        field.assertDoesNotExist()
        ui.runOnIdle { assertEquals(1, posts) }
    }

    @Test fun receiptReplacesFormAtTopAndExposesOnlyConfirmedStatus() {
        var state by mutableStateOf(DeletionUiState(impact = eligible))
        var checks = 0
        var exits = 0
        render(dark = true) { Screen(state, check = { checks++ }, done = { exits++ }) }
        ui.onNodeWithTag("deletion_submit").performScrollTo()
        ui.runOnIdle { state = DeletionUiState(receipt = receipt) }
        ui.onNodeWithText("Deletion receipt").assertIsDisplayed().assert(heading)
        ui.onNodeWithTag("deletion_password").assertDoesNotExist()
        ui.onNodeWithTag("deletion_submit").assertDoesNotExist()
        val status = ui.onNodeWithTag("deletion_status")
        status.assert(announced).assertTextEquals("Waiting for erasure")
        ui.onNodeWithTag("deletion_receipt_token").performScrollTo().assertTextEquals("synthetic-code")
        ui.onNodeWithTag("deletion_check_status").performScrollTo().assertHeightIsAtLeast(48.dp).performClick()
        ui.runOnIdle {
            assertEquals(1, checks)
            state = state.copy(receipt = receipt.copy(status = "running"))
        }
        status.assertTextEquals("Erasure in progress")
        ui.runOnIdle { state = state.copy(receipt = receipt.copy(status = "completed")) }
        status.assertTextEquals("Erasure complete")
        ui.onNodeWithTag("deletion_done").performScrollTo().assertHeightIsAtLeast(48.dp).performClick()
        ui.runOnIdle { assertEquals(1, exits) }
    }

    @Test fun missingCodeAndUnknownStatusNeverSuggestCompletion() {
        render { Screen(DeletionUiState(receipt = receipt.copy(receiptToken = null, status = "unknown"))) }
        ui.onNodeWithTag("deletion_status").assertTextEquals("Erasure status unavailable")
        ui.onNodeWithTag("deletion_receipt_token").assertDoesNotExist()
        ui.onNodeWithTag("deletion_check_status").performScrollTo().assertIsNotEnabled()
        ui.onNodeWithTag("deletion_done").performScrollTo().assertIsEnabled()
    }

    @Test fun deletionAndSharedStatusColoursMeetBodyContrast() {
        for (night in listOf(false, true)) {
            val colors = risePalette(night)
            assertTrue(contrast(colors.error, colors.background) >= 4.5f)
            assertTrue(contrast(colors.onError, colors.error) >= 4.5f)
            assertTrue(contrast(colors.onErrorContainer, colors.errorContainer) >= 4.5f)
            assertTrue(contrast(colors.onSurface, colors.surfaceVariant) >= 4.5f)
            assertTrue(contrast(colors.outline, colors.background) >= 3f)
        }
        val brightest = landscapeInk.compositeOver(Color.White)
        assertTrue(contrast(landscapeCaption, brightest) >= 4.5f)
        assertTrue(contrast(landscapeBody, brightest) >= 4.5f)
    }
}
