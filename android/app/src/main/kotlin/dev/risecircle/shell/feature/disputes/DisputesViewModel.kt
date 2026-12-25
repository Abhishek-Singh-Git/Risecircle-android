package dev.risecircle.shell.feature.disputes

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import dev.risecircle.shell.feature.challenges.CompetitionActions
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class DisputesUiState(
    val loading: Boolean = false,
    val dispute: DisputeViewDto? = null,
    val draftStatement: String = "",
    val error: String? = null
)

@HiltViewModel
class DisputesViewModel @Inject constructor(
    private val repo: DisputesRepository,
    private val savedState: SavedStateHandle
) : ViewModel() {

    @Inject internal lateinit var actions: CompetitionActions
    private val _ui = MutableStateFlow(DisputesUiState())
    val ui: StateFlow<DisputesUiState> = _ui.asStateFlow()
    private var task: Job? = null
    private val attempt = savedState.get<String>("attemptId")
    internal fun enter(id: String?) {
        val known = id ?: savedState.get<String>("caseRef") ?: attempt?.let { actions.caseFor(it) }
        if (known != null) loadDispute(known)
        else if (attempt != null) perform(null, false) { repo.findByAttempt(attempt) }
    }
    internal fun hide() {
        task?.cancel()
        _ui.update { DisputesUiState(draftStatement = it.draftStatement) }
    }

    fun updateStatement(text: String) {
        if (text.codePointCount(0, text.length) <= 1000) _ui.update { it.copy(draftStatement = text) }
    }

    fun loadDispute(caseId: String) = perform(caseId, false) { repo.getDispute(caseId) }

    fun openAppeal(attemptId: String) {
        if (attempt != null && attempt != attemptId) return
        val known = savedState.get<String>("caseRef") ?: actions.caseFor(attemptId)
        if (known != null) return loadDispute(known)
        val text = _ui.value.draftStatement.trim()
        if (text.isNotEmpty()) perform(null, true) { repo.openDispute(attemptId, text) }
    }

    fun submitStatement(caseId: String) {
        val text = _ui.value.draftStatement.trim()
        if (text.isNotEmpty() && _ui.value.dispute?.caseId == caseId) {
            perform(caseId, true) { repo.putStatement(caseId, text) }
        }
    }

    private fun perform(id: String?, write: Boolean, request: suspend () -> Outcome<DisputeViewDto>) {
        if (_ui.value.loading) return
        _ui.update { it.copy(loading = true, dispute = null, error = null) }
        task = viewModelScope.launch {
            val initial = request()
            ensureActive()
            val conflict = write && id == null && initial is Outcome.Denied && initial.status == 409
            val result = if (conflict && attempt != null) repo.findByAttempt(attempt) else initial
            ensureActive()
            if (!write && id == null && result is Outcome.Denied && result.status == 404) {
                _ui.update { DisputesUiState(draftStatement = it.draftStatement) }
                return@launch
            }
            when (result) {
                is Outcome.Received -> {
                    val case = result.value
                    if ((attempt != null && case.attemptId != attempt) || (id != null && id != case.caseId)) {
                        _ui.update { it.copy(loading = false, error = "That reference doesn’t match this attempt.") }
                    } else {
                        savedState["caseRef"] = case.caseId
                        actions.caseFor(case.attemptId, case.caseId)
                        _ui.update { DisputesUiState(dispute = case,
                            draftStatement = if (write && !conflict) "" else it.draftStatement) }
                    }
                }
                else -> _ui.update { it.copy(loading = false, error = if (conflict || (result is Outcome.Denied && result.status == 409))
                    "The window may have closed or an appeal already exists. Check your case reference."
                    else result.issue()) }
            }
        }
    }
}
