package dev.risecircle.shell.feature.challenges

import androidx.lifecycle.SavedStateHandle
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.AcceptedResponse
import dev.risecircle.shell.core.network.AuthApi
import dev.risecircle.shell.core.network.LoginRequest
import dev.risecircle.shell.core.network.MeProfileResponse
import dev.risecircle.shell.core.network.OtpSendRequest
import dev.risecircle.shell.core.network.PasswordResetConfirmRequest
import dev.risecircle.shell.core.network.PasswordResetRequest
import dev.risecircle.shell.core.network.PasswordResetVerifyRequest
import dev.risecircle.shell.core.network.ProtectedAuthApi
import dev.risecircle.shell.core.network.RefreshRequest
import dev.risecircle.shell.core.network.RegisterRequest
import dev.risecircle.shell.core.network.ResetGrantResponse
import dev.risecircle.shell.core.network.SessionTokensResponse
import dev.risecircle.shell.core.network.VerifyOtpRequest
import dev.risecircle.shell.core.session.LocalAccountCleaner
import dev.risecircle.shell.core.session.RefreshVault
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.time.Instant
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.Response

@OptIn(ExperimentalCoroutinesApi::class)
class ChallengesViewModelTest {
    private val dispatcher = StandardTestDispatcher()

    private val testDispatchers = object : AppDispatchers {
        override val main: CoroutineDispatcher = dispatcher
        override val io: CoroutineDispatcher = dispatcher
        override val default: CoroutineDispatcher = dispatcher
    }

    @Before
    fun setup() {
        Dispatchers.setMain(dispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    private suspend fun makeSessionManager(): SessionManager {
        val authApi = object : AuthApi {
            override suspend fun register(key: String, body: RegisterRequest): Response<AcceptedResponse> = error("unused")
            override suspend fun sendOtp(body: OtpSendRequest): Response<AcceptedResponse> = error("unused")
            override suspend fun verifyOtp(body: VerifyOtpRequest): Response<Unit> = error("unused")
            override suspend fun login(body: LoginRequest): Response<SessionTokensResponse> = error("unused")
            override suspend fun refresh(body: RefreshRequest): Response<SessionTokensResponse> = error("unused")
            override suspend fun requestPasswordReset(body: PasswordResetRequest): Response<AcceptedResponse> =
                error("unused")
            override suspend fun verifyPasswordReset(body: PasswordResetVerifyRequest): Response<ResetGrantResponse> =
                error("unused")
            override suspend fun confirmPasswordReset(body: PasswordResetConfirmRequest): Response<Unit> = error("unused")
        }
        val protectedApi = object : ProtectedAuthApi {
            override suspend fun logout(authorization: String): Response<Unit> = error("unused")
            override suspend fun logoutAll(authorization: String): Response<Unit> = error("unused")
            override suspend fun me(authorization: String): Response<MeProfileResponse> {
                assertEquals("Bearer a1", authorization)
                return Response.success(
                    MeProfileResponse("u1", "a@example.com", "Alice", "UTC", "active", "2026-12-13T00:00:00Z")
                )
            }
        }
        val vault = object : RefreshVault {
            private var refreshToken: String? = null
            private var pendingLogout = false

            override suspend fun saveRefreshToken(token: String) { refreshToken = token }
            override suspend fun readRefreshToken(): String? = refreshToken
            override suspend fun clearRefreshToken() { refreshToken = null }
            override suspend fun setPendingRemoteLogout(pending: Boolean) { pendingLogout = pending }
            override suspend fun isPendingRemoteLogout(): Boolean = pendingLogout
        }
        val cleaner = object : LocalAccountCleaner {
            override suspend fun clearAll(): Unit = error("unused")
        }
        val manager = SessionManager(authApi, protectedApi, vault, cleaner, testDispatchers)
        manager.onLoginSuccess(SessionTokensResponse("a1", "r1", 600, "session-1"))
        assertTrue(manager.state.value is SessionState.Authenticated)
        return manager
    }

    @Test
    fun draftMetadataPersistsAcrossSavedStateAndZeroCountdownReloads() = runTest(dispatcher) {
        var listCalls = 0
        val fakeApi = object : ChallengesApi {
            override suspend fun createChallenge(
                authorization: String,
                circleId: String,
                body: ChallengeCreateRequestDto
            ): Response<ChallengeViewDto> = error("unused")

            override suspend fun listMyChallenges(authorization: String): Response<ChallengeListResponseDto> {
                assertEquals("Bearer a1", authorization)
                listCalls++
                return Response.success(ChallengeListResponseDto(emptyList()))
            }

            override suspend fun getAttempt(authorization: String, attemptId: String): Response<AttemptViewDto> =
                error("unused")

            override suspend fun decideAttempt(
                authorization: String,
                attemptId: String,
                body: AttemptDecisionRequestDto
            ): Response<AttemptViewDto> = error("unused")
        }
        val repo = ChallengesRepository(fakeApi, makeSessionManager(), testDispatchers)
        val saved = SavedStateHandle()
        val vm = ChallengesViewModel(repo, saved)

        vm.updateDraft(conditions = "Run 5km", stakes = "Coffee", hoursAhead = 12, mode = "manual_proof")
        vm.toggleParticipant("u1")
        vm.toggleParticipant("u2")
        vm.toggleParticipant("u1")

        // Recreate ViewModel with same SavedStateHandle
        val recreated = ChallengesViewModel(repo, saved)
        assertEquals("Run 5km", recreated.ui.value.draftConditions)
        assertEquals(setOf("u2"), recreated.ui.value.selectedParticipantIds)

        // Zero remaining time triggers authoritative reload and rejects local decision
        val pastDeadline = Instant.ofEpochMilli(1000L).toString()
        recreated.onServerClockTick(2000L, listOf(pastDeadline))
        advanceUntilIdle()
        assertTrue(listCalls >= 1)

        val callsBeforeDecision = listCalls
        recreated.decideAttempt("att-1", "accept", pastDeadline)
        // Read the synchronous rejection before the queued refresh clears the message.
        assertEquals("Deadline reached. Reloaded authoritative status.", recreated.ui.value.error)
        advanceUntilIdle()
        assertTrue(listCalls > callsBeforeDecision)
    }
}
