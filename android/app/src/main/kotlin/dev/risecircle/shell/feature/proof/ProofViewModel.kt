package dev.risecircle.shell.feature.proof

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.upload.UploadPutResult
import dev.risecircle.shell.core.ui.issue
import dev.risecircle.shell.feature.challenges.CompetitionActions
import dev.risecircle.shell.feature.challenges.ReviewVote
import java.security.MessageDigest
import java.util.UUID
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class ProofCaptureKind { PHOTO, SCREENSHOT, SHORT_VIDEO }

data class ProofUiState(
    val loading: Boolean = false,
    val selectedKind: ProofCaptureKind = ProofCaptureKind.PHOTO,
    val intentId: String? = null,
    val uploadState: String? = null,
    val submissionState: String? = null,
    val reviewDueAt: String? = null,
    val activeGrantId: String? = null,
    val isViewing: Boolean = false,
    val viewConsumed: Boolean = false,
    val confirmationUncertain: Boolean = false,
    val transientBytes: ByteArray? = null,
    val error: String? = null,
    val confirmed: Boolean = false,
    val verdict: String? = null,
    val readyAssetId: String? = null
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is ProofUiState) return false
        return loading == other.loading &&
            selectedKind == other.selectedKind &&
            intentId == other.intentId &&
            uploadState == other.uploadState &&
            readyAssetId == other.readyAssetId &&
            submissionState == other.submissionState &&
            reviewDueAt == other.reviewDueAt &&
            activeGrantId == other.activeGrantId &&
            isViewing == other.isViewing &&
            viewConsumed == other.viewConsumed &&
            confirmationUncertain == other.confirmationUncertain &&
            transientBytes.contentEquals(other.transientBytes) &&
            error == other.error && confirmed == other.confirmed && verdict == other.verdict
    }

    override fun hashCode(): Int = intentId.hashCode()
}

@HiltViewModel
class ProofViewModel @Inject constructor(
    private val repo: ProofRepository,
    private val savedState: SavedStateHandle
) : ViewModel() {

    private val _ui = MutableStateFlow(
        ProofUiState(
            intentId = savedState.get<String>(KEY_INTENT_ID),
            viewConsumed = savedState.get<Boolean>(KEY_VIEW_CONSUMED) ?: false
        )
    )
    val ui: StateFlow<ProofUiState> = _ui.asStateFlow()

    @Inject internal lateinit var actions: CompetitionActions
    @Inject lateinit var threads: AppDispatchers
    private var viewing: Job? = null
    private var acknowledged: String? = null
    private var action: Job? = null
    private var verifiedAttempt: String? = null

    internal fun vote(id: String, version: Int, verdict: String) {
        if (_ui.value.loading || _ui.value.verdict != null || version < 1) return
        _ui.update { it.copy(loading = true, error = null) }
        action = viewModelScope.launch {
            val result = actions.review(id, ReviewVote(verdict, version))
            if (result is Outcome.Received && result.value.id == id) {
                _ui.update { it.copy(loading = false, verdict = result.value.outcome) }
            } else _ui.update { it.copy(loading = false, error =
                if (result is Outcome.Received) "Result unavailable." else result.issue()) }
        }
    }

    internal fun invalidMedia() {
        _ui.update { it.copy(error = "Can’t read this item. Check the file type, size and duration.") }
    }

    fun selectCaptureKind(kind: ProofCaptureKind) {
        _ui.update { it.copy(selectedKind = kind, error = null) }
    }

    fun onPickerCancelled() {
        _ui.update { it.copy(loading = false, error = "Selection cancelled. No proof uploaded.") }
    }

    // Retain the old parameter for callers. Only authenticated status can supply an asset.
    @Suppress("UNUSED_PARAMETER")
    fun uploadSyntheticOrPicked(attemptId: String, mime: String, bytes: ByteArray, assetIdForSubmit: String? = null) {
        if (_ui.value.loading || _ui.value.submissionState != null || _ui.value.readyAssetId != null) {
            bytes.fill(0)
            return
        }
        verifiedAttempt = null
        _ui.update { it.copy(loading = true, error = null, intentId = null, uploadState = null) }
        savedState.remove<String>(KEY_INTENT_ID)
        action = viewModelScope.launch {
            try {
                val sha256 = withContext(threads.default) {
                    MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
                }
                when (val intentRes = repo.createUploadIntent(attemptId, mime, bytes.size.toLong(), sha256)) {
                    is Outcome.Received -> {
                        val intent = intentRes.value
                        savedState[KEY_INTENT_ID] = intent.intentId
                        _ui.update { it.copy(intentId = intent.intentId, uploadState = "uploading") }
                        when (val putRes = repo.uploadToQuarantine(intent.url, intent.requiredHeaders, bytes)) {
                            UploadPutResult.Uploaded -> {
                                when (val confRes = repo.confirmUpload(intent.intentId)) {
                                    is Outcome.Received -> {
                                        if (confRes.value.intentId != intent.intentId) {
                                            _ui.update { it.copy(loading = false, uploadState = null,
                                                error = "Could not confirm this upload. Check its status.") }
                                        } else {
                                            _ui.update { it.copy(loading = false, uploadState = confRes.value.state) }
                                            if (confRes.value.state == "ready") checkUpload(attemptId)
                                        }
                                    }
                                    else -> _ui.update { it.copy(loading = false, uploadState = null, error = outcomeMessage(confRes)) }
                                }
                            }
                            UploadPutResult.DisallowedHost ->
                                _ui.update { it.copy(loading = false, uploadState = null, error = "Blocked untrusted storage host.") }
                            is UploadPutResult.Rejected ->
                                _ui.update { it.copy(loading = false, uploadState = null, error = "Upload rejected (${putRes.code}).") }
                            UploadPutResult.NetworkError ->
                                _ui.update { it.copy(loading = false, uploadState = null, error = "Network interrupted during upload.") }
                        }
                    }
                    else -> _ui.update { it.copy(loading = false, error = outcomeMessage(intentRes)) }
                }
            } catch (cancelled: kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (_: IllegalArgumentException) {
                _ui.update { it.copy(loading = false, uploadState = null, error = "Couldn’t validate the upload instructions.") }
            } finally {
                bytes.fill(0)
            }
        }
    }

    fun refreshUploadStatus() = checkUpload(null)

    internal fun checkUpload(attemptId: String?) {
        val iid = _ui.value.intentId ?: return
        if (_ui.value.loading || _ui.value.submissionState != null) return
        verifiedAttempt = null
        _ui.update { it.copy(loading = true, error = null, readyAssetId = null) }
        action = viewModelScope.launch {
            when (val res = repo.getUploadStatus(iid)) {
                is Outcome.Received -> {
                    val status = res.value
                    if (status.intentId != iid || (attemptId != null && status.attemptId != attemptId)) {
                        _ui.update { it.copy(loading = false, uploadState = null,
                            error = "This upload could not be matched to your attempt.") }
                        return@launch
                    }
                    val asset = status.assetId?.takeIf { id ->
                        status.state == "ready" && status.rejectionReason == null && id != iid &&
                            runCatching { UUID.fromString(id).toString() == id }.getOrDefault(false)
                    }
                    verifiedAttempt = if (asset != null) status.attemptId else null
                    _ui.update { it.copy(
                        loading = false, uploadState = status.state, readyAssetId = asset,
                        error = when {
                            status.rejectionReason != null -> "Validation rejected: ${status.rejectionReason}"
                            status.state == "ready" && asset == null ->
                                "No proof is available to submit. Check your challenge before trying again."
                            else -> null
                        }
                    ) }
                }
                else -> _ui.update { it.copy(loading = false, uploadState = null, error = outcomeMessage(res)) }
            }
        }
    }

    fun submitReadyAsset(attemptId: String, assetId: String) {
        val current = _ui.value
        if (current.loading || current.submissionState != null || current.readyAssetId != assetId ||
            current.uploadState != "ready" || attemptId != verifiedAttempt) return
        verifiedAttempt = null
        _ui.value = current.copy(loading = true, error = null, readyAssetId = null)
        action = viewModelScope.launch {
            val result = repo.submitProof(attemptId, assetId)
            val receipt = (result as? Outcome.Received)?.value
            if (receipt != null && receipt.attemptId == attemptId && receipt.state == "waiting_review" &&
                receipt.submissionId.isNotBlank() && receipt.reviewDueAt.isNotBlank()) {
                _ui.update { it.copy(loading = false, uploadState = null,
                    submissionState = receipt.state, reviewDueAt = receipt.reviewDueAt) }
            } else {
                _ui.update { it.copy(loading = false, uploadState = null,
                    error = "Submission unconfirmed. Check your challenge before trying again.") }
            }
        }
    }

    fun openOneTimeProof(attemptId: String) {
        if (_ui.value.viewConsumed) {
            _ui.update { it.copy(error = "One-time proof has already been consumed.") }
            return
        }
        if (_ui.value.loading) return
        _ui.update { it.copy(loading = true, error = null) }
        viewing = viewModelScope.launch {
            when (val grantRes = repo.createViewGrant(attemptId)) {
                is Outcome.Received -> {
                    savedState[KEY_VIEW_CONSUMED] = true
                    _ui.update { it.copy(viewConsumed = true) }
                    val opaque = grantRes.value.path.removePrefix("/v1/media/view/")
                    if (opaque == grantRes.value.path || !opaque.matches(Regex("[a-zA-Z0-9_-]{1,128}"))) {
                        _ui.update { it.copy(loading = false, error = "Unable to open this proof.") }
                        return@launch
                    }
                    when (val bytesRes = repo.fetchOneTimeBytes(opaque)) {
                        is Outcome.Received -> {
                            _ui.update {
                                it.copy(
                                    loading = false,
                                    activeGrantId = grantRes.value.grantId,
                                    isViewing = true,
                                    viewConsumed = true,
                                    transientBytes = bytesRes.value
                                )
                            }
                        }
                        else -> _ui.update { it.copy(loading = false, error = outcomeMessage(bytesRes)) }
                    }
                }
                else -> _ui.update { it.copy(loading = false, error = outcomeMessage(grantRes)) }
            }
        }
    }

    fun acknowledgeFirstFrameRendered(grantId: String) {
        if (_ui.value.activeGrantId != grantId || acknowledged == grantId) return
        acknowledged = grantId
        viewModelScope.launch {
            val success = repo.confirmView(grantId) is Outcome.Received
            _ui.update { it.copy(confirmed = success, confirmationUncertain = !success) }
        }
    }

    fun disposeTransientViewer() {
        val opening = viewing?.isActive == true
        viewing?.cancel()
        val old = _ui.value
        if (old.activeGrantId != null || opening) {
            _ui.update { it.copy(isViewing = false, transientBytes = null, activeGrantId = null, loading = false) }
            old.transientBytes?.fill(0)
        }
    }

    override fun onCleared() {
        _ui.value.transientBytes?.fill(0)
    }

    private fun outcomeMessage(outcome: Outcome<*>): String = when (outcome) {
        is Outcome.Denied -> "Rejected (${outcome.status}): ${outcome.problem.name.lowercase().replace('_', ' ')}."
        is Outcome.Unavailable -> "Offline or service temporarily unavailable."
        Outcome.Unknown -> "Unexpected network error."
        is Outcome.Received -> ""
    }

    companion object {
        private const val KEY_INTENT_ID = "proof_intent_id"
        private const val KEY_VIEW_CONSUMED = "proof_view_consumed"
    }
}
