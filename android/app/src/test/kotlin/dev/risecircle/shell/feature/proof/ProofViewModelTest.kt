package dev.risecircle.shell.feature.proof

import androidx.lifecycle.SavedStateHandle
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.upload.ProofUploadClient
import dev.risecircle.shell.core.network.upload.UploadPutResult
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.storage.TokenStore
import java.io.File
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import okhttp3.ResponseBody
import org.junit.After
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
        val dir = createTempDir("proof_vm_test")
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
    fun uploadClientRejectsUntrustedHostAndSavedStateNeverCachesProofBytes() = runTest(dispatcher) {
        val client = ProofUploadClient()
        val badHostRes = client.putConditional(
            signedUrl = "https://evil.example.com/quarantine/x",
            requiredHeaders = mapOf("If-None-Match" to "*"),
            bytes = byteArrayOf(1, 2, 3)
        )
        assertEquals(UploadPutResult.DisallowedHost, badHostRes)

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
            ): Response<ViewGrantResponseDto> = error("unused")
            override suspend fun fetchOneTimeStream(
                authorization: String,
                cacheControl: String,
                opaque: String
            ): Response<ResponseBody> = error("unused")
            override suspend fun confirmView(authorization: String, grantId: String): Response<Unit> = error("unused")
        }
        val repo = ProofRepository(fakeApi, client, makeSessionManager(), testDispatchers)
        val saved = SavedStateHandle(mapOf("proof_view_consumed" to true, "proof_intent_id" to "intent-1"))
        val vm = ProofViewModel(repo, saved)

        // Second open blocked once viewConsumed is true
        vm.openOneTimeProof("att-1")
        assertTrue(vm.ui.value.error?.contains("already been consumed") == true)

        // Dispose clears transient bytes
        vm.disposeTransientViewer()
        assertNull(vm.ui.value.transientBytes)
    }
}
