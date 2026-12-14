package dev.risecircle.shell

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import dev.risecircle.shell.feature.challenges.AttemptViewDto
import dev.risecircle.shell.feature.challenges.ChallengeViewDto
import dev.risecircle.shell.feature.challenges.ChallengesScreen
import dev.risecircle.shell.feature.challenges.ChallengesUiState
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class ChallengesJourneyTest {
    @get:Rule
    val rule = createComposeRule()

    @Test
    fun creatorFormAndPendingInvitationRenderWithAuthoritativeStatus() {
        var decidedChoice: String? = null
        val pending = AttemptViewDto(
            attemptId = "att-1",
            challengeId = "ch-1",
            circleId = "cir-1",
            participantId = "me",
            reviewerId = "friend-1",
            mode = "manual_proof",
            state = "invited",
            version = 1,
            conditions = "Read 20 pages",
            stakes = "Tea treat",
            deadline = "2026-12-20T12:00:00Z"
        )
        val state = ChallengesUiState(
            challenges = listOf(
                ChallengeViewDto(
                    challengeId = "ch-1",
                    circleId = "cir-1",
                    creatorId = "friend-1",
                    conditions = "Read 20 pages",
                    stakes = "Tea treat",
                    deadline = "2026-12-20T12:00:00Z",
                    mode = "manual_proof",
                    attempts = listOf(pending)
                )
            )
        )

        rule.setContent {
            ChallengesScreen(
                state = state,
                circleId = "cir-1",
                availableMembers = listOf("friend-2" to "Sam"),
                availableGoals = emptyList(),
                remainingSecondsProvider = { 120L },
                onUpdateDraft = { _, _, _, _ -> },
                onToggleParticipant = {},
                onSelectGoal = {},
                onCreateChallenge = {},
                onDecideAttempt = { _, choice, _ -> decidedChoice = choice },
                onReportParty = {},
                onBlockParty = {},
                onBack = {}
            )
        }

        rule.onNodeWithText("Challenges").assertIsDisplayed()
        rule.onNodeWithText("Pending Invitations (1)").assertIsDisplayed()
        rule.onNodeWithText("Read 20 pages").assertIsDisplayed()
        rule.onNodeWithText("Accept").performClick()
        assertEquals("accept", decidedChoice)
    }
}
