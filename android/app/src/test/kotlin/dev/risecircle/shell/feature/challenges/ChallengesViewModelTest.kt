package dev.risecircle.shell.feature.challenges

import androidx.lifecycle.SavedStateHandle
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.ProblemDetail
import dev.risecircle.shell.core.network.Transport
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.storage.TokenStore
import java.io.File
import java.time.Instant
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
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

    private fun makeSessionManager(): SessionManager {
        val dir = createTempDir("challenges_vm_test")
        dir.deleteOnExit()
        return SessionManager(
            authApi = object : dev.risecircle.shell.core.network.AuthApi {
                override suspend fun register(body: dev.risecircle.shell.core.network.RegisterRequest) = error("unused")
                override suspend fun verifyEmail(body: dev.risecircle.shell.core.network.VerifyEmailRequest) = error("unused")
                override suspend fun login(body: dev.risecircle.shell.core.network.LoginRequest) = error("unused")
                override suspend fun refresh(body: dev.risecircle.shell.core.network.RefreshRequest) = error("unused")
                override suspend fun logout(authorization: String) = error("unused")
                override suspend fun recoverRequest(body: dev.risecircle.shell.core.network.RecoverRequest) = error("unused")
                override suspend fun recoverVerify(body: dev.risecircle.shell.core.network.RecoverVerifyRequest) = error("unused")
                override suspend fun recoverConfirm(body: dev.risecircle.shell.core.network.RecoverConfirmRequest) = error("unused")
                override suspend fun me(authorization: String) = error("unused")
            },
            store = TokenStore(File(dir, "tokens.json")),
            threads = testDispatchers
        )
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

        recreated.decideAttempt("att-1", "accept", pastDeadline)
        assertEquals("Deadline reached. Reloaded authoritative status.", recreated.ui.value.error)
    }
}
