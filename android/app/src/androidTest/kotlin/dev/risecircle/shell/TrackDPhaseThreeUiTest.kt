package dev.risecircle.shell

import android.graphics.Bitmap
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.core.ui.RiseTheme
import dev.risecircle.shell.feature.challenges.AttemptViewDto
import dev.risecircle.shell.feature.challenges.ChallengeViewDto
import dev.risecircle.shell.feature.challenges.ChallengesScreen
import dev.risecircle.shell.feature.challenges.ChallengesUiState
import dev.risecircle.shell.feature.challenges.history.ChallengeHistoryScreen
import dev.risecircle.shell.feature.proof.ProofScreen
import dev.risecircle.shell.feature.proof.ProofUiState
import dev.risecircle.shell.feature.proof.ProofViewer
import dev.risecircle.shell.feature.rankings.DailyScoreDto
import dev.risecircle.shell.feature.rankings.RankingsResponseDto
import dev.risecircle.shell.feature.rankings.RankingsScreen
import dev.risecircle.shell.feature.rankings.RankingsUiState
import dev.risecircle.shell.feature.rankings.StandingEntryDto
import dev.risecircle.shell.feature.rituals.RitualDto
import dev.risecircle.shell.feature.rituals.RitualMemberDto
import dev.risecircle.shell.feature.rituals.RitualsScreen
import dev.risecircle.shell.feature.rituals.RitualsUiState
import java.io.ByteArrayOutputStream
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.Dispatchers
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class TrackDPhaseThreeUiTest {
    @get:Rule val ui = createComposeRule()
    private val deadline = "2026-12-25T17:00:00Z"
    private val attempt = AttemptViewDto("a", "ch", "c", "friend", "me", "manual_proof",
        "waiting_review", 4, "Read a chapter", deadline = deadline)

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


    @Test fun invitationFiltersGoalsByExactUnit() {
        var chosen: String? = null
        var accepted = ""
        val invitation = attempt.copy(mode = "log_rule", state = "invited",
            participantId = "me", reviewerId = "friend", requiredUnit = "minutes", targetAmount = 30)
        val challenge = ChallengeViewDto("ch", "c", "friend", "Read", deadline = deadline,
            mode = "log_rule", attempts = listOf(invitation))
        val state = ChallengesUiState(challenges = listOf(challenge),
            goals = mapOf("g1" to "Reading", "g2" to "Walking"),
            goalUnits = mapOf("g1" to "minutes", "g2" to "km"))
        render {
            ChallengesScreen(state, "c", emptyList(), state.goals.toList(),
                { 120L }, { _, _, _, _ -> }, {}, { chosen = it }, {},
                { id, choice, _ -> if (choice == "accept") accepted = id }, {}, {}, {})
        }
        reveal("Target: 30 minutes")
        ui.onNodeWithText("Choose Walking").assertDoesNotExist()
        tap("Choose Reading")
        tap("Accept")
        assertEquals("g1", chosen)
        assertEquals("a", accepted)
    }

    @Test fun reviewerSeesOnlyOwnCircleAndCanOpenProofAtDoubleType() {
        var opened = ""
        val other = attempt.copy(attemptId = "b", circleId = "outside", conditions = "Outside")
        val challenge = ChallengeViewDto("ch", "c", "me", "Read", deadline = deadline,
            mode = "manual_proof", attempts = listOf(attempt, other))
        render {
            ChallengesScreen(ChallengesUiState(challenges = listOf(challenge)), "c", emptyList(), emptyList(),
                { 120L }, { _, _, _, _ -> }, {}, {}, {}, { _, _, _ -> }, {}, {}, {}, actor = "me",
                onProof = { id, reviewer -> if (reviewer) opened = id })
        }
        reveal("Read a chapter")
        ui.onNodeWithText("Outside").assertDoesNotExist()
        tap("Review proof")
        assertEquals("a", opened)
    }

    @Test fun archiveShowsAuthorizedNamesAndOpensTheRightAttempt() {
        var id = ""
        render(true) {
            ChallengeHistoryScreen(listOf(attempt.copy(state = "failed")), mapOf("c/friend" to "Asha"), { id = it }, {})
        }
        reveal("Participant: Asha | Status: failed")
        tap("Open Appeal / View Status")
        assertEquals("a", id)
    }

    @Test fun readyUploadIsNeverAnnouncedAsSubmitted() {
        render {
            ProofScreen(ProofUiState(intentId = "i", uploadState = "ready"), "a", false,
                {}, {}, { _, _ -> }, {}, {}, {}, {})
        }
        reveal("Upload · ready")
        reveal("Check upload status")
        ui.onNodeWithText("Submit proof for review").assertDoesNotExist()
        ui.onNodeWithText("Submitted", substring = true).assertDoesNotExist()
    }

    @Test fun validatedProofRequiresExplicitAccessibleSubmit() {
        val asset = "e1f534a8-14ae-46f7-9012-d414066cda25"
        var submitted: String? = null
        render(dark = true) {
            ProofScreen(ProofUiState(intentId = "i", uploadState = "ready", readyAssetId = asset),
                "a", false, {}, {}, { _, _ -> }, {}, {}, {}, {}, submit = { submitted = it })
        }
        assertEquals(null, submitted)
        tap("Submit proof for review")
        assertEquals(asset, submitted)
        ui.onNodeWithText("Submitted", substring = true).assertDoesNotExist()
    }

    @Test fun imageAcknowledgesOnceAfterRendering() {
        val calls = AtomicInteger()
        val image = Bitmap.createBitmap(20, 20, Bitmap.Config.ARGB_8888)
        image.eraseColor(android.graphics.Color.GREEN)
        val bytes = ByteArrayOutputStream().use { out ->
            image.compress(Bitmap.CompressFormat.PNG, 100, out)
            out.toByteArray()
        }
        image.recycle()
        render { ProofViewer(bytes, Dispatchers.IO, { calls.incrementAndGet() }, {}) }
        ui.waitUntil(timeoutMillis = 10000) { calls.get() == 1 }
        ui.waitForIdle()
        assertEquals(1, calls.get())
    }

    @Test fun unreadableProofNeverConfirmsAFrame() {
        val calls = AtomicInteger()
        val bytes = byteArrayOf(1, 2, 3)
        render(true) { ProofViewer(bytes, Dispatchers.IO, { calls.incrementAndGet() }, {}) }
        ui.waitUntil(timeoutMillis = 8000) {
            runCatching { ui.onNodeWithText("Playback interrupted", substring = true).assertIsDisplayed() }.isSuccess
        }
        assertEquals(0, calls.get())
    }

    @Test fun rankingsExplainUnknownUsageAndMovementInWords() {
        val board = RankingsResponseDto("c", "2026-12-21", "w", 2, true,
            entries = listOf(StandingEntryDto("me", 1, 10)))
        val score = DailyScoreDto("2026-12-22", "c", 1, 10, false, null, 10, 1, true)
        render(true) {
            RankingsScreen(RankingsUiState("c", rankings = board, previousRanks = mapOf("me" to 3),
                dailyScore = score), {}, {}, { _, _ -> }, {}, {}, actor = "me")
        }
        reveal("Lower use · unavailable")
        tap("How scoring works")
        reveal("Up 2 since last refresh")
    }

    @Test fun inviteeMayDeclineButCannotCancelTheSeries() {
        val ritual = RitualDto("ritual", "c", "friend", "Read", organizerZone = "UTC",
            durationMinutes = 15, recurrence = "weekly", status = "active",
            members = listOf(RitualMemberDto("me", "participant", "invited")), occurrences = emptyList())
        var choice = ""
        render { RitualsScreen(RitualsUiState(listOf(ritual)), {}, { _, action -> choice = action },
            {}, {}, {}, actor = "me") }
        tap("Decline Read")
        ui.onNodeWithText("Cancel series").assertDoesNotExist()
        assertEquals("decline", choice)
    }
}
