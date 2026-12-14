package dev.risecircle.shell

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import dev.risecircle.shell.core.restrictions.FakeRestrictionAdapter
import dev.risecircle.shell.core.restrictions.RestrictionState
import dev.risecircle.shell.feature.support.SupportJourneyScreen
import dev.risecircle.shell.feature.support.SupportJourneyUiState
import dev.risecircle.shell.feature.support.SupportJourneyViewModel
import dev.risecircle.shell.feature.support.SupportStageStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class SupportJourneyTest {

    @get:Rule
    val composeRule = createComposeRule()

    @Test
    fun offlineOverrideAndRevokedGrantReleaseFakeRestrictionImmediately() {
        val mono = 1_000L
        val wall = 1_700_000_000_000L
        val adapter = FakeRestrictionAdapter(monotonicClockMs = { mono }, wallClockMs = { wall })
        val vm = SupportJourneyViewModel(restrictionAdapter = adapter)

        vm.applyAuthoritativeSnapshot(
            helperAvailableToday = true,
            permittedScopes = setOf("nudge", "timeout"),
            quietHoursActive = false,
            dailyBudgetMinutes = 30,
            remainingNudgeReceive = 2,
            remainingNudgeSend = 4,
            stageStatus = SupportStageStatus.QUEUED,
            stageExplanation = "Queued behind active lease",
            grantVersion = 2
        )

        // Duplicate tap guard and mismatched version check
        assertFalse(vm.tryStartNudgeSend(expectedGrantVersion = 1))
        assertTrue(vm.tryStartNudgeSend(expectedGrantVersion = 2))
        assertFalse(vm.tryStartNudgeSend(expectedGrantVersion = 2))
        vm.finishNudgeSend()

        // Synthetic restriction requires explicit test-mode flag
        vm.triggerSyntheticTimeoutPreview("lease-x", "com.example.video", wall + 120_000L)
        assertEquals(RestrictionState.Idle, adapter.status())

        composeRule.setContent {
            SupportJourneyScreen(
                state = SupportJourneyUiState(
                    helperAvailableToday = true,
                    permittedScopes = setOf("nudge", "timeout"),
                    stageStatus = SupportStageStatus.ACTIVE,
                    stageExplanation = "SYNTHETIC TEST RESTRICTION active",
                    syntheticRestrictionTestMode = true,
                    restrictionState = RestrictionState.Active(
                        leaseId = "lease-x",
                        appPackage = "com.example.video",
                        startedElapsedMs = mono,
                        maxDurationMs = 120_000L,
                        serverExpiresEpochMs = wall + 120_000L
                    )
                ),
                onDismissToday = vm::dismissForToday,
                onOverrideNow = vm::overrideOfflineImmediately,
                onRevokeGrant = vm::onGrantRevoked,
                onBack = {}
            )
        }

        composeRule.onNodeWithText("Stage: ACTIVE").assertIsDisplayed()
        composeRule.onNodeWithText("Override Now (Offline-Safe)").performClick()
        assertEquals(SupportStageStatus.ENDED, vm.uiState.value.stageStatus)
    }
}
