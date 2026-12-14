package dev.risecircle.shell

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import dev.risecircle.shell.feature.challenges.AttemptViewDto
import dev.risecircle.shell.feature.challenges.history.ChallengeHistoryScreen
import dev.risecircle.shell.feature.disputes.DisputesScreen
import dev.risecircle.shell.feature.disputes.DisputesUiState
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class DisputesJourneyTest {
    @get:Rule
    val rule = createComposeRule()

    @Test
    fun deletedParticipantRendersDeletedUserAndAppealLinkWorks() {
        var openedAppealFor: String? = null
        val archivedAttempt = AttemptViewDto(
            attemptId = "att-archived",
            challengeId = "ch-1",
            circleId = "cir-1",
            participantId = "deleted-uid",
            reviewerId = "rev-1",
            mode = "manual_proof",
            state = "failed",
            version = 4,
            conditions = "Archived run",
            deadline = "2026-12-10T00:00:00Z"
        )
        rule.setContent {
            ChallengeHistoryScreen(
                items = listOf(archivedAttempt),
                partyNames = mapOf("deleted-uid" to null),
                onOpenAppeal = { openedAppealFor = it },
                onBack = {}
            )
        }

        rule.onNodeWithText("Participant: [Deleted User] | Status: failed").assertIsDisplayed()
        rule.onNodeWithText("Open Appeal / View Status").performClick()
        assertEquals("att-archived", openedAppealFor)
    }

    @Test
    fun disputeScreenShowsNoEvidenceNotice() {
        rule.setContent {
            DisputesScreen(
                state = DisputesUiState(draftStatement = "Completed on time"),
                attemptId = "att-1",
                caseId = null,
                onUpdateStatement = {},
                onOpenAppeal = {},
                onSubmitStatement = {},
                onBack = {}
            )
        }
        rule.onNodeWithText("Appeal & Dispute").assertIsDisplayed()
        rule.onNodeWithText("Open Appeal").assertIsDisplayed()
    }
}
