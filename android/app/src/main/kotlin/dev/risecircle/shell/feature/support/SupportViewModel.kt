package dev.risecircle.shell.feature.support

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class SupportUiState(
    val loading: Boolean = false,
    val actions: List<SupportActionDto> = emptyList(),
    val remainingReceiveToday: Int = 3,
    val remainingSendToday: Int = 5,
    val conflictOrQuotaMessage: String? = null
)

@HiltViewModel
class SupportViewModel @Inject constructor(
    private val repository: SupportRepository
) : ViewModel() {

    private val _uiState = MutableStateFlow(SupportUiState())
    val uiState: StateFlow<SupportUiState> = _uiState.asStateFlow()

    fun refresh() {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(loading = true, conflictOrQuotaMessage = null)
            when (val res = repository.loadSupport()) {
                is Outcome.Received -> {
                    _uiState.value = _uiState.value.copy(
                        loading = false,
                        actions = res.value.actions,
                        remainingReceiveToday = res.value.remainingNudgeReceiveToday,
                        remainingSendToday = res.value.remainingNudgeSendToday
                    )
                }
                is Outcome.Unavailable -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    conflictOrQuotaMessage = "Offline"
                )
                else -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    conflictOrQuotaMessage = "Unable to load support inbox"
                )
            }
        }
    }

    fun sendNudge(contractId: String, message: String, version: Int) {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(loading = true, conflictOrQuotaMessage = null)
            when (val res = repository.sendNudge(contractId, message, version)) {
                is Outcome.Received -> {
                    _uiState.value = _uiState.value.copy(
                        loading = false,
                        remainingSendToday = res.value.remainingSenderDaily
                    )
                    refresh()
                }
                is Outcome.Denied -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    conflictOrQuotaMessage = "Nudge rejected (${res.status}): ${res.problem.name.lowercase().replace('_', ' ')}"
                )
                is Outcome.Unavailable -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    conflictOrQuotaMessage = "Offline"
                )
                Outcome.Unknown -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    conflictOrQuotaMessage = "Nudge failed"
                )
            }
        }
    }
}
