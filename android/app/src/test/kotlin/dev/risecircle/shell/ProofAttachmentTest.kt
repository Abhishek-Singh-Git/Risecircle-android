package dev.risecircle.shell

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.viewModelScope
import dev.risecircle.shell.core.network.upload.ProofUploadClient
import dev.risecircle.shell.feature.proof.ProofRepository
import dev.risecircle.shell.feature.proof.ProofUiState
import dev.risecircle.shell.feature.proof.ProofViewModel
import dev.risecircle.shell.feature.proof.createProofApi
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ProofAttachmentTest {
    private val fixture = IntegrationFixture()
    private val ready = File(checkNotNull(System.getProperty("rise.contracts")), "proof-ready.json").readText()
    private val fields = Json.parseToJsonElement(ready).jsonObject
    private val intent = fields.getValue("intent_id").jsonPrimitive.content
    private val attempt = fields.getValue("attempt_id").jsonPrimitive.content
    private val asset = fields.getValue("asset_id").jsonPrimitive.content
    private val saved = SavedStateHandle(mapOf("proof_intent_id" to intent))
    private lateinit var model: ProofViewModel

    @Before fun start() = runBlocking<Unit> {
        Dispatchers.setMain(Dispatchers.Default)
        fixture.server.start()
        fixture.signIn()
        model = ProofViewModel(ProofRepository(createProofApi(fixture.origin, true),
            ProofUploadClient(), fixture.sessions, fixture.threads), saved)
    }

    @After fun stop() {
        if (::model.isInitialized) model.viewModelScope.cancel()
        fixture.server.shutdown()
        Dispatchers.resetMain()
    }

    private suspend fun idle(): ProofUiState = withTimeout(5000) { model.ui.first { !it.loading } }

    private suspend fun status(body: String): ProofUiState {
        fixture.reply(body, 200)
        model.checkUpload(attempt)
        val state = idle()
        fixture.request("GET", "/v1/uploads/$intent")
        return state
    }

    @Test fun onlyExplicitSubmissionSendsVerifiedReferenceOnce() = runBlocking<Unit> {
        assertEquals(asset, status(ready).readyAssetId)
        assertEquals(setOf("proof_intent_id"), saved.keys())
        model.submitReadyAsset(intent, asset)
        model.submitReadyAsset(attempt, intent)
        assertEquals(2, fixture.server.requestCount)
        fixture.reply("""{"submission_id":"a16ca67e-befd-4913-9cd9-e2e97561f080","attempt_id":"$attempt",
            "state":"waiting_review","version":3,"submitted_at":"2026-12-23T10:00:00Z",
            "review_due_at":"2026-12-23T22:00:00Z"}""", 200)
        model.submitReadyAsset(attempt, asset)
        model.submitReadyAsset(attempt, asset)
        val state = idle()
        val post = fixture.request("POST", "/v1/attempts/$attempt/submit")
        assertEquals(Json.parseToJsonElement("""{"asset_id":"$asset"}"""),
            Json.parseToJsonElement(post.body.readUtf8()))
        assertEquals("waiting_review", state.submissionState)
        assertEquals("2026-12-23T22:00:00Z", state.reviewDueAt)
        assertNull(state.readyAssetId)
        assertEquals(3, fixture.server.requestCount)
    }

    @Test fun mismatchedMissingAndUnvalidatedReferencesNeverEnableSubmit() = runBlocking<Unit> {
        val legacy = JsonObject(fields - "asset_id").toString()
        val invalid = listOf(legacy, ready.replace(asset, intent), ready.replace(intent, asset),
            ready.replace(attempt, intent), ready.replace("ready", "validating"),
            ready.replace(asset, "bad-id"), JsonObject(fields + ("asset_id" to JsonNull)).toString())
        for (body in invalid) {
            assertNull(status(body).readyAssetId)
            model.submitReadyAsset(attempt, asset)
            assertNull(model.ui.value.submissionState)
        }
        assertEquals(1 + invalid.size, fixture.server.requestCount)
    }

    @Test fun rejectedSubmissionRequiresFreshStatusAndNeverClaimsSuccess() = runBlocking<Unit> {
        assertEquals(asset, status(ready).readyAssetId)
        fixture.reply(status = 409)
        model.submitReadyAsset(attempt, asset)
        val result = idle()
        fixture.request("POST", "/v1/attempts/$attempt/submit")
        assertNull(result.submissionState)
        assertNull(result.readyAssetId)
        assertNotNull(result.error)
        model.submitReadyAsset(attempt, asset)
        assertEquals(3, fixture.server.requestCount)
    }
}
