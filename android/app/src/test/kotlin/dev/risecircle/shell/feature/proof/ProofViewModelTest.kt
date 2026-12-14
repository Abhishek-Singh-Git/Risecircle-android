package dev.risecircle.shell.feature.proof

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
import dev.risecircle.shell.core.network.upload.ProofUploadClient
import dev.risecircle.shell.core.network.upload.UploadPutResult
import dev.risecircle.shell.core.session.LocalAccountCleaner
import dev.risecircle.shell.core.session.RefreshVault
import dev.risecircle.shell.core.session.SessionManager
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import okhttp3.ResponseBody
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.Response

@OptIn(ExperimentalCoroutinesApi::class)
class ProofViewModelTest {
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
        val authApi = object : AuthApi {
            override suspend fun register(key: String, body: RegisterRequest): Response<AcceptedResponse> = error("unused")
            override suspend fun sendOtp(body: OtpSendRequest): Response<AcceptedResponse> = error("unused")
            override suspend fun verifyOtp(body: VerifyOtpRequest): Response<Unit> = error("unused")
            override suspend fun login(body: LoginRequest): Response<SessionTokensResponse> = error("unused")
            override suspend fun refresh(body: RefreshRequest): Response<SessionTokensResponse> {
                assertEquals("r1", body.refreshToken)
                return Response.success(SessionTokensResponse("a1", "r2", 600, "session-1"))
            }
            override suspend fun requestPasswordReset(body: PasswordResetRequest): Response<AcceptedResponse> =
                error("unused")
            override suspend fun verifyPasswordReset(body: PasswordResetVerifyRequest): Response<ResetGrantResponse> =
                error("unused")
            override suspend fun confirmPasswordReset(body: PasswordResetConfirmRequest): Response<Unit> = error("unused")
        }
        val protectedApi = object : ProtectedAuthApi {
            override suspend fun logout(authorization: String): Response<Unit> = error("unused")
            override suspend fun logoutAll(authorization: String): Response<Unit> = error("unused")
            override suspend fun me(authorization: String): Response<MeProfileResponse> = error("unused")
        }
        val vault = object : RefreshVault {
            private var refreshToken: String? = "r1"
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
        return SessionManager(authApi, protectedApi, vault, cleaner, testDispatchers)
    }

    @Test
    fun uploadClientRejectsUntrustedHostAndSavedStateNeverCachesProofBytes() = runTest(dispatcher) {
        val client = ProofUploadClient()
        val badHostRes = client.putConditional(
            signedUrl = "https://evil.example.com/quarantine/x",
            requiredHeaders = mapOf("If-None-Match" to "*"),
            bytes = byteArrayOf(1, 2, 3)
        )
        assertEquals(UploadPutResult.DisallowedHost, badHostRes)

        val proofBytes = byteArrayOf(4, 5, 6)
        var grantCalls = 0
        val fakeApi = object : ProofApi {
            override suspend fun createUploadIntent(
                authorization: String,
                attemptId: String,
                body: UploadIntentRequestDto
            ): Response<UploadIntentResponseDto> = error("unused")
            override suspend fun confirmUpload(
                authorization: String,
                intentId: String
            ): Response<UploadConfirmResponseDto> = error("unused")
            override suspend fun getUploadStatus(
                authorization: String,
                intentId: String
            ): Response<UploadStatusResponseDto> = error("unused")
            override suspend fun submitProof(
                authorization: String,
                attemptId: String,
                body: SubmitProofRequestDto
            ): Response<SubmitProofResponseDto> = error("unused")
            override suspend fun createViewGrant(
                authorization: String,
                attemptId: String
            ): Response<ViewGrantResponseDto> {
                grantCalls++
                return Response.success(
                    ViewGrantResponseDto("grant-1", "/v1/media/view/opaque-1", "2030-01-01T00:00:00Z")
                )
            }
            override suspend fun fetchOneTimeStream(
                authorization: String,
                cacheControl: String,
                opaque: String
            ): Response<ResponseBody> {
                assertEquals("opaque-1", opaque)
                assertEquals("no-store", cacheControl)
                return Response.success(proofBytes.toResponseBody())
            }
            override suspend fun confirmView(authorization: String, grantId: String): Response<Unit> = error("unused")
        }
        val repo = ProofRepository(fakeApi, client, makeSessionManager(), testDispatchers)
        val saved = SavedStateHandle(mapOf("proof_intent_id" to "intent-1"))
        val vm = ProofViewModel(repo, saved)
        vm.openOneTimeProof("att-1")
        advanceUntilIdle()
        assertArrayEquals(proofBytes, vm.ui.value.transientBytes)
        assertEquals(setOf("proof_intent_id", "proof_view_consumed"), saved.keys())
        assertEquals("intent-1", saved.get<String>("proof_intent_id"))
        assertTrue(saved.get<Boolean>("proof_view_consumed") == true)

        vm.disposeTransientViewer()
        assertNull(vm.ui.value.transientBytes)

        // Recreating the viewer restores the consumed flag without restoring the bytes.
        val restored = ProofViewModel(repo, saved)
        assertNull(restored.ui.value.transientBytes)
        restored.openOneTimeProof("att-1")
        assertTrue(restored.ui.value.error?.contains("already been consumed") == true)
        advanceUntilIdle()
        assertEquals(1, grantCalls)
    }
}
