package dev.risecircle.shell

import androidx.lifecycle.SavedStateHandle
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.network.originRetrofit
import dev.risecircle.shell.feature.challenges.AttemptViewDto
import dev.risecircle.shell.feature.challenges.ChallengesRepository
import dev.risecircle.shell.feature.challenges.ChallengesViewModel
import dev.risecircle.shell.feature.challenges.CompetitionActions
import dev.risecircle.shell.feature.challenges.CompetitionApi
import dev.risecircle.shell.feature.challenges.ReviewVote
import dev.risecircle.shell.feature.challenges.RitualProposal
import dev.risecircle.shell.feature.challenges.TeamProposal
import dev.risecircle.shell.feature.challenges.acceptsUnit
import dev.risecircle.shell.feature.disputes.DisputesRepository
import dev.risecircle.shell.feature.disputes.DisputesViewModel
import dev.risecircle.shell.feature.disputes.createDisputesApi
import dev.risecircle.shell.feature.challenges.canAppeal
import dev.risecircle.shell.feature.challenges.createChallengesApi
import dev.risecircle.shell.feature.challenges.history.participantLabel
import dev.risecircle.shell.feature.challenges.otherParty
import dev.risecircle.shell.feature.proof.IMAGE_LIMIT
import dev.risecircle.shell.feature.proof.VIDEO_LIMIT
import dev.risecircle.shell.feature.proof.isMp4
import dev.risecircle.shell.feature.proof.readBounded
import dev.risecircle.shell.feature.rankings.ProgressionDto
import dev.risecircle.shell.feature.rankings.RankingsRepository
import dev.risecircle.shell.feature.rankings.RankingsResponseDto
import dev.risecircle.shell.feature.rankings.RankingsUiState
import dev.risecircle.shell.feature.rankings.RankingsViewModel
import dev.risecircle.shell.feature.rankings.StandingEntryDto
import dev.risecircle.shell.feature.rankings.blank
import dev.risecircle.shell.feature.rankings.comparableRanks
import dev.risecircle.shell.feature.rankings.createRankingsApi
import dev.risecircle.shell.feature.rankings.nextMonday
import dev.risecircle.shell.feature.rituals.OccurrenceDto
import dev.risecircle.shell.feature.rituals.RitualsRepository
import dev.risecircle.shell.feature.rituals.RitualsViewModel
import dev.risecircle.shell.feature.rituals.canCheckIn
import dev.risecircle.shell.feature.rituals.createRitualsApi
import dev.risecircle.shell.feature.rituals.failure
import dev.risecircle.shell.feature.rituals.validStart
import java.time.Instant
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TrackDPhaseThreeTest {
    private val attempt = AttemptViewDto("a", "ch", "c", "p", "r", "manual_proof", "failed", 3,
        "Read", deadline = "2026-12-23T12:00:00Z")
    private val board = RankingsResponseDto("c", "2026-12-21", "w", 3, true,
        entries = listOf(StandingEntryDto("p", 2, 10)))
    private val now = Instant.parse("2026-12-22T12:00:00Z")

    @Test fun logCriteriaMatchExactUnitsAndRejectMissingTargets() {
        val legacy = """{"attempt_id":"a","challenge_id":"ch","circle_id":"c","participant_id":"p",
            "reviewer_id":"r","mode":"log_rule","state":"invited","version":1,
            "conditions":"Study","deadline":"2026-12-26T10:00:00Z"}"""
        val old = Json.decodeFromString(AttemptViewDto.serializer(), legacy)
        assertFalse(old.acceptsUnit("minutes"))
        val payload = legacy.dropLast(1) + ""","required_unit":"minutes","target_amount":30}"""
        val current = Json.decodeFromString(AttemptViewDto.serializer(), payload)
        assertTrue(current.acceptsUnit("minutes"))
        assertFalse(current.acceptsUnit("Minutes"))
        assertFalse(current.acceptsUnit("km"))
        assertFalse(current.acceptsUnit(null))
        assertFalse(current.copy(targetAmount = null).acceptsUnit("minutes"))
        assertFalse(current.copy(mode = "manual_proof").acceptsUnit("minutes"))
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    @Test fun discoverAppealByAttemptAndRejectWrongCase() = runBlocking<Unit> {
        val fixture = IntegrationFixture()
        fixture.server.start()
        Dispatchers.setMain(Dispatchers.Default)
        try {
            fixture.signIn()
            val repo = DisputesRepository(createDisputesApi(fixture.origin, true),
                fixture.sessions, fixture.threads)
            val actions = CompetitionActions(fixture.sessions,
                originRetrofit(fixture.origin, false).create(CompetitionApi::class.java))
            val saved = SavedStateHandle(mapOf("attemptId" to "a"))
            val model = DisputesViewModel(repo, saved).also { it.actions = actions }
            val response = """{"case_id":"case","attempt_id":"a","initial_outcome":"failed",
                "status":"open","provisional":true,"version":1,"statement_due_at":"$now",
                "review_target_at":"$now","opened_at":"$now","statements":[]}"""
            fixture.reply(response.replace("\"a\"", "\"other\""), 200)
            model.enter(null)
            withTimeout(5000) { model.ui.first { !it.loading && it.error != null } }
            fixture.request("GET", "/v1/attempts/a/disputes")
            assertNull(model.ui.value.dispute)
            assertNull(actions.caseFor("a"))
            fixture.reply(response, 200)
            model.enter(null)
            val loaded = withTimeout(5000) { model.ui.first { it.dispute != null } }
            fixture.request("GET", "/v1/attempts/a/disputes")
            assertEquals("case", loaded.dispute?.caseId)
            assertEquals("case", saved.get<String>("caseRef"))
            model.hide()
            assertNull(model.ui.value.dispute)
        } finally {
            Dispatchers.resetMain()
            fixture.server.shutdown()
        }
    }

    @Test fun safetyActionsAlwaysTargetTheOtherParty() {
        assertEquals("p", attempt.otherParty("r"))
        assertEquals("r", attempt.otherParty("p"))
        assertNull(attempt.otherParty("unrelated"))
        assertNull(attempt.copy(reviewerId = "p").otherParty("p"))
    }

    @Test fun onlySettledEligibleResultsOfferAnAppeal() {
        listOf("failed", "passed", "unreviewed_pass").forEach { assertTrue(attempt.copy(state = it).canAppeal()) }
        listOf("expired", "voided", "declined", "waiting_review").forEach { assertFalse(attempt.copy(state = it).canAppeal()) }
    }

    @Test fun unknownNamesStayDistinctFromExplicitDeletion() {
        assertEquals("Name unavailable", participantLabel(attempt, mapOf("other/p" to "Ada")))
        assertEquals("Ada", participantLabel(attempt, mapOf("c/p" to "Ada")))
        assertEquals("[Deleted User]", participantLabel(attempt, mapOf("p" to null)))
    }

    @Test fun routedDraftAndGoalNeverEnterTheNavigationBundle() {
        val fixture = IntegrationFixture()
        fixture.server.start()
        try {
            val saved = SavedStateHandle(mapOf("circleId" to "c"))
            val repo = ChallengesRepository(createChallengesApi(fixture.origin, true), fixture.sessions, fixture.threads)
            val model = ChallengesViewModel(repo, saved)
            model.updateDraft("Private text", "private stakes")
            model.toggleParticipant("p")
            model.selectGoal("goal")
            assertEquals("Private text", model.ui.value.draftConditions)
            assertEquals(setOf("circleId"), saved.keys())
            assertTrue(ChallengesViewModel(repo, saved).ui.value.draftConditions.isEmpty())
        } finally { fixture.server.shutdown() }
    }

    @Test fun archiveAndReviewUseBearerHistoryQueryAndExactVersion() = runBlocking<Unit> {
        val fixture = IntegrationFixture()
        fixture.server.start()
        try {
            fixture.signIn()
            val actions = CompetitionActions(fixture.sessions,
                originRetrofit(fixture.origin, false).create(CompetitionApi::class.java))
            fixture.reply("""{"challenges":[]}""", 200)
            assertTrue(actions.archive() is Outcome.Received)
            assertEquals("/v1/me/challenges?view=history", fixture.request("GET", "/v1/me/challenges").path)
            fixture.reply("""{"attempt_id":"a","outcome":"unreviewed_pass"}""", 200)
            val result = actions.review("a", ReviewVote("pass", 7))
            assertTrue(result is Outcome.Received && result.value.outcome == "unreviewed_pass")
            val request = fixture.request("POST", "/v1/attempts/a/review")
            val body = Json.parseToJsonElement(request.body.readUtf8()).jsonObject
            assertEquals("7", body["expected_version"].toString())
            assertEquals(setOf("expected_version", "verdict"), body.keys)
        } finally { fixture.server.shutdown() }
    }

    @Test fun rosterAndRitualSendOnlySelectedMembersToTheChosenCircle() = runBlocking<Unit> {
        val fixture = IntegrationFixture()
        fixture.server.start()
        try {
            fixture.signIn()
            val actions = CompetitionActions(fixture.sessions,
                originRetrofit(fixture.origin, false).create(CompetitionApi::class.java))
            fixture.reply()
            actions.team("c", TeamProposal("pair", "2026-12-28", listOf("p")))
            val team = fixture.request("POST", "/v1/circles/c/teams")
            assertEquals("""["p"]""", Json.parseToJsonElement(team.body.readUtf8()).jsonObject["member_ids"].toString())
            fixture.reply()
            actions.ritual("c", RitualProposal("Read", listOf("p"), "UTC", "2026-12-23T12:00", 20, "weekly", 2))
            val ritual = fixture.request("POST", "/v1/circles/c/rituals")
            val body = Json.parseToJsonElement(ritual.body.readUtf8()).jsonObject
            assertEquals("2", body["occurrence_count"].toString())
            assertEquals("""["p"]""", body["member_ids"].toString())
        } finally { fixture.server.shutdown() }
    }

    @Test fun selectionReadsExactBytesAndRejectsOverflowOrEmptyStreams() {
        val data = byteArrayOf(4, 8, 15, 16)
        assertArrayEquals(data, readBounded(data.inputStream(), 4))
        assertNull(readBounded(data.inputStream(), 3))
        assertNull(readBounded(byteArrayOf().inputStream(), 4))
        assertEquals(8_388_608, IMAGE_LIMIT)
        assertEquals(26_214_400, VIDEO_LIMIT)
        assertFalse(isMp4(data))
        assertTrue(isMp4("0000ftypisom".encodeToByteArray()))
    }

    @Test fun rankMovementRequiresSameCircleWeekFormatAndNonRegressingRevision() {
        assertEquals(mapOf("p" to 2), board.comparableRanks(board.copy(revision = 2)))
        listOf(board.copy(circleId = "other"), board.copy(weekStart = "2026-12-14"),
            board.copy(format = "pair"), board.copy(revision = 4)).forEach {
            assertTrue(board.comparableRanks(it).isEmpty())
        }
        assertEquals("2026-12-28", nextMonday(board.weekStart))
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    @Test fun accessLossClearsRealBoardAndRitualViewModels() = runBlocking<Unit> {
        val fixture = IntegrationFixture()
        fixture.server.start()
        Dispatchers.setMain(Dispatchers.Default)
        try {
            fixture.signIn()
            val boardModel = RankingsViewModel(RankingsRepository(createRankingsApi(fixture.origin, true),
                fixture.sessions, fixture.threads), fixture.threads)
            val ritualModel = RitualsViewModel(RitualsRepository(createRitualsApi(fixture.origin, true),
                fixture.sessions, fixture.threads), fixture.threads)
            fixture.reply("""{"circle_id":"c","week_start":"2026-12-21","week_key":"w","revision":1,"provisional":true}""", 200)
            fixture.reply("""{"weeks":[]}""", 200)
            fixture.reply("""{"xp_total":10,"verified_win_count":1,"badges":[]}""", 200)
            fixture.reply("""{"invites":[]}""", 200)
            fixture.reply("""{"circle_id":"c","date":"2026-12-22","wins":1,"win_points":10,"usage_available":false,"total":10,"version":1,"provisional":true}""", 200)
            boardModel.loadBoard("c", "2026-12-22")
            val loaded = withTimeout(8000) { boardModel.ui.first { !it.loading } }
            assertEquals(10, loaded.dailyScore?.total)
            assertEquals(10, loaded.progression?.xpTotal)
            fixture.reply(status = 403)
            boardModel.loadBoard("c", "2026-12-22")
            val cleared = withTimeout(8000) { boardModel.ui.first { !it.loading } }
            assertTrue(cleared.error != null)
            assertNull(cleared.rankings)
            assertNull(cleared.dailyScore)
            assertNull(cleared.progression)

            fixture.reply("""{"rituals":[{"ritual_id":"r","circle_id":"c","organizer_id":"u","title":"Walk","organizer_zone":"UTC","duration_minutes":30,"recurrence":"once","status":"active","members":[],"occurrences":[]}]}""", 200)
            ritualModel.refresh()
            assertEquals(1, withTimeout(8000) { ritualModel.ui.first { !it.loading } }.rituals.size)
            fixture.reply(status = 403)
            ritualModel.checkIn("o")
            val denied = withTimeout(8000) { ritualModel.ui.first { !it.loading } }
            assertTrue(denied.rituals.isEmpty() && denied.error != null)
            assertNull(denied.notice)
        } finally {
            Dispatchers.resetMain()
            fixture.server.shutdown()
        }
    }

    @Test fun failedRefreshRetainsOnlySelection() {
        val old = RankingsUiState("c", rankings = board, previousRanks = mapOf("p" to 5),
            progression = ProgressionDto(20, 2, emptyList()))
        assertEquals(RankingsUiState("c"), old.blank())
    }

    @Test fun ritualWindowIncludesBoundariesAndExcludesCompletedOrCancelledSlots() {
        val slot = OccurrenceDto("o", 1, now.toString(), now.plusSeconds(300).toString(), "scheduled", 0, false)
        assertFalse(slot.canCheckIn(now.minusSeconds(1)))
        assertTrue(slot.canCheckIn(now))
        assertTrue(slot.canCheckIn(now.plusSeconds(300)))
        assertFalse(slot.canCheckIn(now.plusSeconds(301)))
        assertFalse(slot.copy(myCheckedIn = true).canCheckIn(now))
        assertFalse(slot.copy(status = "cancelled").canCheckIn(now))
    }

    @Test fun invalidOrMissingWallTimeCannotBeScheduled() {
        assertTrue(validStart("2026-12-23 12:00", "Asia/Kolkata", now))
        assertFalse(validStart("2027-01-28 12:00", "UTC", now))
        assertFalse(validStart("2026-03-08 02:30", "America/New_York", Instant.parse("2026-03-01T00:00:00Z")))
    }

    @Test fun deniedAndUnconfirmedRitualActionsNeverReturnOldRows() {
        val denied = Outcome.Denied(403, Problem.FORBIDDEN).failure(true)
        assertTrue(denied.rituals.isEmpty())
        assertFalse(denied.delayedSync)
        val unknown = Outcome.Unknown.failure(true)
        assertTrue(unknown.delayedSync)
        assertTrue(unknown.error.orEmpty().contains("unconfirmed"))
        assertNull(unknown.notice)
    }
}
