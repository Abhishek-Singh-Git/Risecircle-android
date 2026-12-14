package dev.risecircle.shell.feature.disputes

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import javax.inject.Inject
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

    private val _ui = MutableStateFlow(
        DisputesUiState(draftStatement = savedState.get<String>(KEY_STMT) ?: "")
    )
    val ui: StateFlow<DisputesUiState> = _ui.asStateFlow()

    fun updateStatement(text: String) {
        val bounded = text.take(1000)
        savedState[KEY_STMT] = bounded
        _ui.update { it.copy(draftStatement = bounded, error = null) }
    }

    fun loadDispute(caseId: String) {
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val res = repo.getDispute(caseId)) {
                is Outcome.Ok -> _ui.update { it.copy(loading = false, dispute = res.value) }
                else -> _ui.update { it.copy(loading = false, error = outcomeError(res)) }
            }
        }
    }

    fun openAppeal(attemptId: String) {
        val stmt = _ui.value.draftStatement.trim()
        if (stmt.isEmpty()) {
            _ui.update { it.copy(error = "Enter a written statement up to 1000 characters.") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val res = repo.openDispute(attemptId, stmt)) {
                is Outcome.Ok -> {
                    savedState[KEY_STMT] = ""
                    _ui.update { it.copy(loading = false, dispute = res.value, draftStatement = "") }
                }
                else -> _ui.update { it.copy(loading = false, error = outcomeError(res)) }
            }
        }
    }

    fun submitStatement(caseId: String) {
        val stmt = _ui.value.draftStatement.trim()
        if (stmt.isEmpty()) {
            _ui.update { it.copy(error = "Enter a written statement up to 1000 characters.") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val res = repo.putStatement(caseId, stmt)) {
                is Outcome.Ok -> {
                    savedState[KEY_STMT] = ""
                    _ui.update { it.copy(loading = false, dispute = res.value, draftStatement = "") }
                }
                else -> _ui.update { it.copy(loading = false, error = outcomeError(res)) }
            }
        }
    }

    private fun outcomeError(outcome: Outcome<*>): String = when (outcome) {
        is Outcome.Offline -> "Offline — reconnect to update dispute."
        is Outcome.Rejected -> outcome.problem.detail ?: outcome.problem.title ?: "Rejected (${outcome.code})."
        is Outcome.Denied -> "Access denied."
        is Outcome.Unavailable -> "Service unavailable."
        is Outcome.Unknown -> "Unexpected error."
        is Outcome.Ok -> ""
    }

    companion object {
        private const val KEY_STMT = "dispute_draft_statement"
    }
}
