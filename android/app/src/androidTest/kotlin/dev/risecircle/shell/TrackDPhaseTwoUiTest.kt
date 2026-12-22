package dev.risecircle.shell

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import dev.risecircle.shell.core.concurrency.RuntimeModule
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.RiseTheme
import dev.risecircle.shell.core.usage.UsageSnapshot
import dev.risecircle.shell.feature.consent.AgreementRow
import dev.risecircle.shell.feature.consent.ConsentUiState
import dev.risecircle.shell.feature.consent.ContractViewDto
import dev.risecircle.shell.feature.goals.GoalsScreen
import dev.risecircle.shell.feature.goals.GoalsUiState
import dev.risecircle.shell.feature.partners.PartnersScreen
import dev.risecircle.shell.feature.partners.PartnersUiState
import dev.risecircle.shell.feature.recovery.BreathingPhase
import dev.risecircle.shell.feature.recovery.RecoveryScreen
import dev.risecircle.shell.feature.recovery.RecoveryState
import dev.risecircle.shell.feature.support.SupportScreen
import dev.risecircle.shell.feature.support.SupportUiState
import dev.risecircle.shell.feature.today.GoalInstanceDto
import dev.risecircle.shell.feature.today.PendingLogEntry
import dev.risecircle.shell.feature.today.PendingLogStore
import dev.risecircle.shell.feature.today.TodayScreen
import dev.risecircle.shell.feature.today.TodayUiState
import dev.risecircle.shell.feature.wellbeing.WellbeingScreen
import dev.risecircle.shell.feature.wellbeing.WellbeingUiState
import java.time.Instant
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class TrackDPhaseTwoUiTest {
    @get:Rule val ui = createComposeRule()
    private val date = "2026-12-22"
    private val now = "2026-12-22T10:00:00Z"
    private val grant = ContractViewDto("grant", "circle", "me", "friend", 7, "pending",
        mapOf("nudge" to true), expiresAt = "2026-12-23T10:00:00Z", createdAt = now, updatedAt = now)

    private fun render(dark: Boolean = false, content: @Composable () -> Unit) {
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, 2f)) {
                RiseTheme(dark = dark, dynamicColor = false, reduceMotion = true, content = content)
            }
        }
    }

    private fun reveal(label: String) {
        ui.onNode(hasScrollToIndexAction()).performScrollToNode(hasText(label))
        ui.onNodeWithText(label).performScrollTo().assertIsDisplayed()
    }

    private fun tap(label: String) {
        reveal(label)
        ui.onNodeWithText(label).assertHeightIsAtLeast(48.dp).assertHasClickAction().performClick()
    }

    @Test fun todaySeparatesAnUnconfirmedEntryAndRetriesItsOriginalIdentity() {
        val pending = PendingLogEntry("client", "session", "g", date, 3, 1)
        val goal = GoalInstanceDto("i", "g", "Walk", date, 3, "minutes", 0, false)
        var retry: PendingLogEntry? = null
        render {
            TodayScreen(TodayUiState(localDate = date, instances = listOf(goal), pending = listOf(pending)),
                {}, { _, _ -> error("Unexpected log") }, { _, _, _ -> }, {}, {}, { retry = it }, {}, {}, {}, {}, {})
        }
        reveal("0 of 1")
        reveal("Waiting for confirmation")
        tap("Retry Walk")
        ui.runOnIdle { assertEquals(pending, retry) }
    }

    @Test fun emptyGoalFormCannotSubmitAndUnitSelectionIsExplicit() {
        render(true) {
            GoalsScreen(GoalsUiState(), {}, { _, _, _ -> error("Unexpected goal") }, { _, _, _, _ -> }, {}, {})
        }
        reveal("Create goal")
        ui.onNodeWithText("Create goal").assertIsNotEnabled()
        tap("Unit · Count. Switch to minutes")
        reveal("Unit · Minutes. Switch to count")
    }

    @Test fun helperConfirmsExactVersionAndCannotAcceptUnavailableScope() {
        var current by mutableStateOf(grant)
        var decision: Pair<String, Long>? = null
        render {
            JournalPage("Agreements", null, null) {
                item {
                    AgreementRow(current, "friend", "Sam", false, true,
                        { id, version -> decision = id to version }, { _, _ -> }, {}, {})
                }
            }
        }
        tap("Accept version 7")
        ui.runOnIdle {
            assertEquals("grant" to 7L, decision)
            current = grant.copy(version = 8, scopes = mapOf("total" to true))
        }
        reveal("Accept version 8")
        ui.onNodeWithText("Accept version 8").assertIsNotEnabled()
        reveal("A shared total includes hidden app use. Hiding removes app details only.")
    }

    @Test fun supportWithdrawalUsesRealContractAndNeverAnnouncesOfflineSuccess() {
        var consent by mutableStateOf(ConsentUiState(contracts = listOf(grant.copy(state = "active"))))
        var id: String? = null
        render(true) {
            SupportScreen("Morning", "circle", "me", emptyList(), SupportUiState(loaded = true),
                consent, Instant.parse(now), { _, _, _ -> }, { id = it }, {}, {}, {}, {})
        }
        tap("Withdraw agreement")
        ui.runOnIdle {
            assertEquals("grant", id)
            consent = consent.copy(pendingRevocations = setOf("grant"))
        }
        reveal("Withdrawal pending. Access may continue until confirmed.")
        ui.onNodeWithText("Withdrawal confirmed.").assertDoesNotExist()
        reveal("Retry withdrawal")
    }

    @Test fun availabilityRequiresExplicitConfirmationAndPreservesServerDay() {
        var choice: Triple<String, String, Boolean>? = null
        render {
            PartnersScreen("Morning", "circle", "me", emptyList(), date, PartnersUiState(),
                { id, day, available -> choice = Triple(id, day, available) }, {}, {})
        }
        tap("I’m available")
        ui.runOnIdle { assertNull(choice) }
        tap("Confirm availability")
        ui.runOnIdle { assertEquals(Triple("circle", date, true), choice) }
    }

    @Test fun deniedUsageDropsMeasurementAndSettingsRemainReachable() {
        var state by mutableStateOf(WellbeingUiState(hasUsageAccess = true,
            snapshot = UsageSnapshot.unknown(date, 1, "session")))
        var opened = false
        render(true) { WellbeingScreen(state, { opened = true }, {}) }
        reveal("Unknown")
        ui.runOnIdle { state = WellbeingUiState() }
        reveal("Screen time is unknown while Usage Access is off.")
        ui.onNodeWithText("Observed today").assertDoesNotExist()
        tap("Open Android Usage Access")
        ui.runOnIdle { assertTrue(opened) }
    }

    @Test fun breathingCanPauseAndEndWithMotionDisabledAtDoubleFont() {
        var paused = false
        var ended = false
        render {
            RecoveryScreen(RecoveryState.Breathing("s", 0, cycleIndex = 2, phase = BreathingPhase.EXHALE,
                secondsRemainingInPhase = 4, reducedMotion = true), null, {}, {}, { paused = true },
                { ended = true }, {}, {})
        }
        reveal("Breathe out")
        tap("Pause breathing")
        tap("End breathing")
        ui.runOnIdle { assertTrue(paused && ended) }
    }

    @Test fun reopenedPendingStoreRetainsDeniedEntryUntilExplicitDiscard() = runBlocking<Unit>(Dispatchers.IO) {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        fun store() = PendingLogStore(context, RuntimeModule.dispatchers())
        val key = UUID.randomUUID().toString()
        val row = PendingLogEntry(key, key, "private-$key", date, 2, 5, ownerId = key)
        try {
            store().enqueue(row)
            store().settle(row, Outcome.Denied(401, Problem.UNAUTHORIZED))
            assertEquals(row, store().listForSession(key).single())
            store().settle(row, Outcome.Denied(409, Problem.CONFLICT))
            val saved = store().listForSession(key).single()
            assertTrue(saved.staleDateConflict)
            assertEquals(key, saved.clientUuid)
            assertFalse(store().listForSession("different").any { it.clientUuid == key })
        } finally {
            store().remove(key)
        }
        assertTrue(store().listForSession(key).isEmpty())
    }
}
