package dev.risecircle.shell

import android.app.Application
import androidx.lifecycle.viewModelScope
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.network.originRetrofit
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.usage.UsageCoverage
import dev.risecircle.shell.core.usage.UsageSnapshot
import dev.risecircle.shell.feature.consent.ConsentRepository
import dev.risecircle.shell.feature.consent.ContractCreateRequestDto
import dev.risecircle.shell.feature.consent.ContractReplaceRequestDto
import dev.risecircle.shell.feature.consent.ContractViewDto
import dev.risecircle.shell.feature.consent.WithdrawalResult
import dev.risecircle.shell.feature.consent.createConsentApi
import dev.risecircle.shell.feature.consent.drainWithdrawals
import dev.risecircle.shell.feature.consent.expiryFor
import dev.risecircle.shell.feature.consent.guardedWithdrawals
import dev.risecircle.shell.feature.consent.sendOwnedWithdrawal
import dev.risecircle.shell.feature.consent.supported
import dev.risecircle.shell.feature.consent.withdrawalOwner
import dev.risecircle.shell.feature.goals.GoalsRepository
import dev.risecircle.shell.feature.goals.GoalsViewModel
import dev.risecircle.shell.feature.goals.HistoryApi
import dev.risecircle.shell.feature.goals.createGoalsApi
import dev.risecircle.shell.feature.goals.missedYesterday
import dev.risecircle.shell.feature.goals.validTitle
import dev.risecircle.shell.feature.partners.PartnersRepository
import dev.risecircle.shell.feature.partners.createPartnersApi
import dev.risecircle.shell.feature.recovery.BreathingPhase
import dev.risecircle.shell.feature.recovery.PersistedRecoveryMarker
import dev.risecircle.shell.feature.recovery.RecoveryController
import dev.risecircle.shell.feature.recovery.RecoveryState
import dev.risecircle.shell.feature.support.SupportRepository
import dev.risecircle.shell.feature.support.SupportViewModel
import dev.risecircle.shell.feature.support.canNudge
import dev.risecircle.shell.feature.support.createSupportApi
import dev.risecircle.shell.feature.today.ActivityLogViewDto
import dev.risecircle.shell.feature.today.LogDisposition
import dev.risecircle.shell.feature.today.PendingLogEntry
import dev.risecircle.shell.feature.today.belongsTo
import dev.risecircle.shell.feature.today.createTodayApi
import dev.risecircle.shell.feature.today.logDisposition
import dev.risecircle.shell.feature.today.sendLog
import dev.risecircle.shell.feature.wellbeing.intervention.InterventionRepository
import dev.risecircle.shell.feature.wellbeing.intervention.InterventionRuleDto
import dev.risecircle.shell.feature.wellbeing.intervention.createInterventionsApi
import dev.risecircle.shell.feature.wellbeing.intervention.validPackage
import dev.risecircle.shell.feature.wellbeing.summary
import java.time.Instant
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class TrackDPhaseTwoTest {
    private val f = IntegrationFixture()
    private val now = Instant.parse("2026-12-22T00:00:00Z")
    private val later = "2026-12-23T00:00:00Z"
    private val grant = ContractViewDto("g", "c", "d", "u", 7, "active", mapOf("nudge" to true),
        expiresAt = later, createdAt = now.toString(), updatedAt = now.toString())
    private val log = PendingLogEntry("client", "sid", "goal", "2026-12-22", 2, 0, ownerId = "u")

    @Before fun start() {
        f.server.start()
        Dispatchers.setMain(Dispatchers.Default)
    }

    @After fun stop() {
        Dispatchers.resetMain()
        f.server.shutdown()
    }

    @Test fun staleListCannotReenableGrantAfterWorkerClearsItsPendingRow() {
        val before = setOf(grant.id)
        assertEquals(before, guardedWithdrawals(before, emptySet(), listOf(grant)))
        assertTrue(guardedWithdrawals(before, emptySet(), listOf(grant.copy(state = "revoked"))).isEmpty())
        assertEquals(setOf("new"), guardedWithdrawals(emptySet(), setOf("new"), listOf(grant)))
    }

    @Test fun withdrawalOnlyClearsAnExactRevokedReceiptAndContinuesPastDenials() = runBlocking<Unit> {
        val removed = mutableListOf<String>()
        val status = drainWithdrawals(linkedSetOf("expired", "other", "unknown", "wrong", "unchanged", "g"),
            send = { id ->
                when (id) {
                    "expired" -> Outcome.Denied(401, Problem.UNAUTHORIZED)
                    "other" -> Outcome.Denied(403, Problem.FORBIDDEN)
                    "unknown" -> Outcome.Unknown
                    "unchanged" -> Outcome.Received(grant.copy(id = id))
                    else -> Outcome.Received(grant.copy(state = "revoked"))
                }
            }, clear = { removed.add(it) })
        assertEquals(listOf("g"), removed)
        assertEquals(WithdrawalResult.RETRY, status)
        assertEquals(WithdrawalResult.REVIEW, drainWithdrawals(setOf("404"),
            { Outcome.Denied(404, Problem.NOT_FOUND) }, { error("Denial discarded") }))
    }

    @Test fun mismatchedAccountCannotSendWithdrawalOrActivity() = runBlocking<Unit> {
        f.signIn()
        val active = f.sessions.state.value as SessionState.Authenticated
        val other = active.copy(profile = active.profile.copy(id = "other"))
        val consent = createConsentApi(f.origin, true)
        assertFalse(log.belongsTo(other))
        assertTrue(log.belongsTo(active.copy(sessionId = "reconnected")))
        assertFalse(log.copy(ownerId = null).belongsTo(active.copy(sessionId = "different")))
        assertEquals(Outcome.Unknown, f.sessions.sendOwnedWithdrawal(consent, "g", other.withdrawalOwner()))
        assertEquals(Outcome.Unknown, f.sessions.sendLog(createTodayApi(f.origin, true), log.copy(ownerId = "other")))
        assertEquals(1, f.server.requestCount)
    }

    @Test fun offerAndReplacementSendOnlyChosenScopesAndExactPriorVersion() = runBlocking<Unit> {
        f.signIn()
        val repo = ConsentRepository(Application(), createConsentApi(f.origin, true), f.sessions, f.threads)
        f.reply(status = 403)
        repo.offerContract("c", ContractCreateRequestDto("friend", listOf("nudge"), expiresAt = later))
        val offer = f.request("POST", "/v1/circles/c/contracts").body.readUtf8()
        assertEquals(Json.parseToJsonElement("""{"helper_id":"friend","scopes":["nudge"],"expires_at":"$later"}"""),
            Json.parseToJsonElement(offer))
        f.reply(status = 409)
        val response = repo.replaceContract("g", ContractReplaceRequestDto(7, listOf("reminder"), expiresAt = later))
        assertEquals(409, (response as Outcome.Denied).status)
        val replacement = f.request("POST", "/v1/contracts/g/replace").body.readUtf8()
        assertEquals(Json.parseToJsonElement("""{"version":7,"scopes":["reminder"],"expires_at":"$later"}"""),
            Json.parseToJsonElement(replacement))
        assertEquals(3, f.server.requestCount)
    }

    @Test fun budgetAndAvailabilityPreserveExplicitOptOutWithoutSendingObservationData() = runBlocking<Unit> {
        f.signIn()
        val partners = PartnersRepository(createPartnersApi(f.origin, true), f.sessions)
        f.reply(status = 403)
        partners.setAvailability("c", log.localDate, false)
        val availability = f.request("PUT", "/v1/me/availability").body.readUtf8()
        assertEquals(Json.parseToJsonElement("""{"circle_id":"c","date":"2026-12-22","available":false}"""),
            Json.parseToJsonElement(availability))
        val repo = InterventionRepository(createInterventionsApi(f.origin, true), f.sessions, f.threads)
        f.reply(status = 403)
        repo.saveRules(listOf(InterventionRuleDto("org.example.reader", 45, false)))
        val rules = f.request("PUT", "/v1/me/intervention-rules").body.readUtf8()
        assertEquals(Json.parseToJsonElement("""{"rules":[{"app_package":"org.example.reader","daily_budget_minutes":45,"enabled":false}]}"""),
            Json.parseToJsonElement(rules))
    }

    @Test fun withdrawalUsesBearerAndReturnsAuthoritativeState() = runBlocking<Unit> {
        f.signIn()
        val active = f.sessions.state.value as SessionState.Authenticated
        f.reply("""{"id":"g","circle_id":"c","doer_id":"d","helper_id":"u","version":7,"state":"revoked","scopes":{"nudge":true},"expires_at":"$later","created_at":"$now","updated_at":"$now"}""", 200)
        val result = f.sessions.sendOwnedWithdrawal(createConsentApi(f.origin, true), "g", active.withdrawalOwner())
        f.request("POST", "/v1/contracts/g/revoke")
        assertEquals(Outcome.Received(grant.copy(state = "revoked")), result)
    }

    @Test fun pendingLogsNeedMatchingReceiptAndPreserveFailuresForReview() {
        val receipt = ActivityLogViewDto("l", "goal", "i", "client", log.localDate, 2, 1, "t", "t", 2, false)
        assertEquals(LogDisposition.CONFIRMED, logDisposition(log, Outcome.Received(receipt)))
        for (other in listOf(receipt.copy(clientUuid = "other"), receipt.copy(localDate = "2026-12-23"),
            receipt.copy(goalId = "wrong"), receipt.copy(amount = 3))) {
            assertEquals(LogDisposition.RETRY, logDisposition(log, Outcome.Received(other)))
        }
        for (code in listOf(403, 404, 409, 422)) {
            assertEquals(LogDisposition.REVIEW, logDisposition(log, Outcome.Denied(code, Problem.FORBIDDEN)))
        }
        assertEquals(LogDisposition.RETRY, logDisposition(log, Outcome.Denied(401, Problem.UNAUTHORIZED)))
        assertEquals(LogDisposition.RETRY, logDisposition(log, Outcome.Unavailable()))
        assertEquals(LogDisposition.RETRY, logDisposition(log, Outcome.Unknown))
    }

    @Test fun grantExpiryUnknownScopesAndPendingWithdrawalFailClosed() {
        assertNull(expiryFor(now, 0))
        assertNull(expiryFor(now, 31))
        assertEquals("2027-01-21T00:00:00Z", expiryFor(now, 30))
        assertTrue(grant.canNudge("u", emptySet(), now))
        assertFalse(grant.canNudge("u", setOf("g"), now))
        assertFalse(grant.canNudge("d", emptySet(), now))
        assertFalse(grant.canNudge("u", emptySet(), Instant.parse(later)))
        assertFalse(grant.copy(state = "revoked").canNudge("u", emptySet(), now))
        for (scope in listOf("future", "total", "timeout", "named_app")) {
            assertFalse(grant.copy(scopes = grant.scopes + (scope to true)).supported())
        }
    }

    @Test fun goalHistoryRequiresClosedMissAndTheCorrectServerDay() = runBlocking<Unit> {
        f.signIn()
        val api = originRetrofit(f.origin, false).create(HistoryApi::class.java)
        f.reply("""{"goal_id":"g","current_streak":0,"projection_version":1,"items":[{"local_date":"2026-12-21","amount":2,"target":3,"closed":true,"kept":false}],"next_cursor":null}""", 200)
        val response = f.sessions.withAuthenticatedCall { token -> api.history("Bearer $token", "g") }
        f.request("GET", "/v1/goals/g/history")
        val history = (response as Outcome.Received).value
        val day = history.items.single()
        assertTrue(history.missedYesterday("2026-12-22"))
        assertFalse(history.missedYesterday("2026-12-23"))
        assertFalse(history.copy(items = listOf(day.copy(kept = true))).missedYesterday("2026-12-22"))
        assertFalse(history.copy(items = listOf(day.copy(closed = false))).missedYesterday("2026-12-22"))
    }

    @Test fun goalDenialDropsPreviouslyAuthorizedTitles() = runBlocking<Unit> {
        f.signIn()
        val model = GoalsViewModel(GoalsRepository(createGoalsApi(f.origin, true), f.sessions), f.threads)
        try {
            f.reply("""{"items":[{"id":"g","title":"Walk","target":10,"unit":"minutes","version":2,"created_local_date":"2026-12-22","created_at":"$now","updated_at":"$now"}]}""", 200)
            model.refresh()
            withTimeout(6000) { model.uiState.first { it.goals.isNotEmpty() } }
            f.request("GET", "/v1/goals")
            f.reply(status = 403)
            model.refresh()
            val denied = withTimeout(6000) { model.uiState.first { it.error != null } }
            assertTrue(denied.goals.isEmpty())
            assertFalse(denied.loading)
            f.request("GET", "/v1/goals")
        } finally { model.viewModelScope.cancel() }
    }

    @Test fun nudgeWithUncertainResultReusesEffectAndIgnoresDoubleTap() = runBlocking<Unit> {
        f.signIn()
        val model = SupportViewModel(SupportRepository(createSupportApi(f.origin, true), f.sessions, f.threads))
        try {
            f.reply("""{"actions":[],"remaining_nudge_receive_today":2,"remaining_nudge_send_today":3}""", 200)
            model.refresh()
            withTimeout(6000) { model.uiState.first { it.loaded } }
            f.request("GET", "/v1/me/support")
            f.reply(status = 503)
            model.sendNudge("g", "One step", 7)
            val first = f.request("POST", "/v1/contracts/g/nudges").body.readUtf8()
            withTimeout(6000) { model.uiState.first { !it.loading } }
            f.reply(status = 403)
            model.sendNudge("g", "One step", 7)
            model.sendNudge("g", "One step", 7)
            val retry = f.request("POST", "/v1/contracts/g/nudges").body.readUtf8()
            assertEquals(first, retry)
            assertTrue("effect_id" in Json.parseToJsonElement(first).jsonObject)
            withTimeout(6000) { model.uiState.first { !it.loading } }
            assertFalse(model.uiState.value.loaded)
            assertEquals(4, f.server.requestCount)
        } finally { model.viewModelScope.cancel() }
    }

    @Test fun pausedBreathingSurvivesRecreationAndUsesElapsedTime() {
        var elapsed = 100_000L
        val marker = PersistedRecoveryMarker("b", 1000L, 50000L, 2L, null, 60, pausedAtMs = 5000L)
        val engine = RecoveryController({ elapsed }, { 2L })
        engine.restore(marker, true)
        val paused = engine.state.value as RecoveryState.Breathing
        assertTrue(paused.reducedMotion)
        assertEquals(BreathingPhase.EXHALE, paused.phase)
        assertEquals(6, paused.secondsRemainingInPhase)
        engine.resume()
        elapsed += 6000L
        engine.tick()
        val next = engine.state.value as RecoveryState.Breathing
        assertEquals(2, next.cycleIndex)
        assertEquals(BreathingPhase.INHALE, next.phase)
        elapsed += 40_000L
        engine.tick()
        assertEquals(RecoveryState.Completed("breathing"), engine.state.value)
    }

    @Test fun restoredFocusDoesNotSilentlyRestartAfterReboot() {
        var elapsed = 40_000L
        val marker = PersistedRecoveryMarker("f", 0L, 1200000L, 2L, null, 60)
        val engine = RecoveryController({ elapsed }, { 2L })
        engine.restore(marker, false)
        engine.pause()
        elapsed += 60000L
        engine.resume()
        assertEquals(1160000L, (engine.state.value as RecoveryState.FocusTimer).remainingMs)
        engine.restore(marker.copy(bootCount = 1), false)
        assertTrue((engine.state.value as RecoveryState.FocusTimer).rebootRestartPrompt)
        engine.resume()
        assertTrue((engine.state.value as RecoveryState.FocusTimer).paused)
        engine.cancel()
        assertEquals(RecoveryState.Idle, engine.state.value)
    }

    @Test fun unknownUsageIsNeverMeasuredZeroAndInputsAreBounded() {
        val zero = UsageSnapshot("d", 0L, UsageCoverage.COMPLETE, 1L, "session")
        assertEquals("0 min", zero.summary())
        assertEquals("Unknown", zero.copy(coverage = UsageCoverage.UNKNOWN).summary())
        assertEquals("Unknown", zero.copy(coverage = UsageCoverage.DENIED).summary())
        assertEquals("Unknown", zero.copy(observedSeconds = null).summary())
        assertTrue(validTitle("a".repeat(100)))
        assertFalse(validTitle("a".repeat(101)))
        assertFalse(validTitle("   "))
        assertTrue(validPackage("org.example.reader"))
        assertFalse(validPackage("app name"))
    }
}
