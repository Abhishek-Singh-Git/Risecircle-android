package dev.risecircle.shell.feature.proof

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.upload.UploadPutResult
import java.security.MessageDigest
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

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
    val error: String? = null
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is ProofUiState) return false
        return loading == other.loading &&
            selectedKind == other.selectedKind &&
            intentId == other.intentId &&
            uploadState == other.uploadState &&
            submissionState == other.submissionState &&
            reviewDueAt == other.reviewDueAt &&
            activeGrantId == other.activeGrantId &&
            isViewing == other.isViewing &&
            viewConsumed == other.viewConsumed &&
            confirmationUncertain == other.confirmationUncertain &&
            transientBytes.contentEquals(other.transientBytes) &&
            error == other.error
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

    fun selectCaptureKind(kind: ProofCaptureKind) {
        _ui.update { it.copy(selectedKind = kind, error = null) }
    }

    fun onPickerCancelled() {
        _ui.update { it.copy(loading = false, error = "Selection cancelled. No proof uploaded.") }
    }

    fun uploadSyntheticOrPicked(attemptId: String, mime: String, bytes: ByteArray, assetIdForSubmit: String? = null) {
        val sha256 = MessageDigest.getInstance("SHA-256")
            .digest(bytes)
            .joinToString("") { "%02x".format(it) }
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val intentRes = repo.createUploadIntent(attemptId, mime, bytes.size.toLong(), sha256)) {
                is Outcome.Ok -> {
                    val intent = intentRes.value
                    savedState[KEY_INTENT_ID] = intent.intentId
                    _ui.update { it.copy(intentId = intent.intentId, uploadState = "uploading") }
                    when (val putRes = repo.uploadToQuarantine(intent.url, intent.requiredHeaders, bytes)) {
                        UploadPutResult.Uploaded -> {
                            when (val confRes = repo.confirmUpload(intent.intentId)) {
                                is Outcome.Ok -> {
                                    _ui.update {
                                        it.copy(
                                            loading = false,
                                            uploadState = confRes.value.state
                                        )
                                    }
                                    if (assetIdForSubmit != null) {
                                        submitReadyAsset(attemptId, assetIdForSubmit)
                                    }
                                }
                                else -> _ui.update { it.copy(loading = false, error = outcomeMessage(confRes)) }
                            }
                        }
                        UploadPutResult.DisallowedHost ->
                            _ui.update { it.copy(loading = false, error = "Blocked untrusted storage host.") }
                        is UploadPutResult.Rejected ->
                            _ui.update { it.copy(loading = false, error = "Upload rejected (${putRes.code}).") }
                        UploadPutResult.NetworkError ->
                            _ui.update { it.copy(loading = false, error = "Network interrupted during upload.") }
                    }
                }
                else -> _ui.update { it.copy(loading = false, error = outcomeMessage(intentRes)) }
            }
        }
    }

    fun refreshUploadStatus() {
        val iid = _ui.value.intentId ?: return
        viewModelScope.launch {
            when (val res = repo.getUploadStatus(iid)) {
                is Outcome.Ok -> _ui.update {
                    it.copy(
                        uploadState = res.value.state,
                        error = res.value.rejectionReason?.let { code -> "Validation rejected: $code" }
                    )
                }
                else -> _ui.update { it.copy(error = outcomeMessage(res)) }
            }
        }
    }

    fun submitReadyAsset(attemptId: String, assetId: String) {
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val res = repo.submitProof(attemptId, assetId)) {
                is Outcome.Ok -> _ui.update {
                    it.copy(
                        loading = false,
                        submissionState = res.value.state,
                        reviewDueAt = res.value.reviewDueAt
                    )
                }
                else -> _ui.update { it.copy(loading = false, error = outcomeMessage(res)) }
            }
        }
    }

    fun openOneTimeProof(attemptId: String) {
        if (_ui.value.viewConsumed) {
            _ui.update { it.copy(error = "One-time proof has already been consumed.") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val grantRes = repo.createViewGrant(attemptId)) {
                is Outcome.Ok -> {
                    val opaque = grantRes.value.path.substringAfterLast("/")
                    when (val bytesRes = repo.fetchOneTimeBytes(opaque)) {
                        is Outcome.Ok -> {
                            savedState[KEY_VIEW_CONSUMED] = true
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
        viewModelScope.launch {
            when (repo.confirmView(grantId)) {
                is Outcome.Ok -> _ui.update { it.copy(confirmationUncertain = false) }
                else -> _ui.update { it.copy(confirmationUncertain = true) }
            }
        }
    }

    fun disposeTransientViewer() {
        _ui.update {
            it.copy(
                isViewing = false,
                transientBytes = null,
                activeGrantId = null
            )
        }
    }

    private fun outcomeMessage(outcome: Outcome<*>): String = when (outcome) {
        is Outcome.Offline -> "Offline — reconnect to continue."
        is Outcome.Rejected -> outcome.problem.detail ?: outcome.problem.title ?: "Rejected (${outcome.code})."
        is Outcome.Denied -> "Access denied or proof no longer available."
        is Outcome.Unavailable -> "Service temporarily unavailable."
        is Outcome.Unknown -> "Unexpected network error."
        is Outcome.Ok -> ""
    }

    companion object {
        private const val KEY_INTENT_ID = "proof_intent_id"
        private const val KEY_VIEW_CONSUMED = "proof_view_consumed"
    }
}
