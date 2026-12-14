package dev.risecircle.shell.feature.wellbeing.intervention

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class InterventionUiState(
    val loading: Boolean = false,
    val rules: List<InterventionRuleDto> = emptyList(),
    val stageReason: String? = null,
    val isStale: Boolean = false,
    val dismissedToday: Boolean = false,
    val errorMessage: String? = null
)

@HiltViewModel
class InterventionViewModel @Inject constructor(
    private val repository: InterventionRepository
) : ViewModel() {

    private val _uiState = MutableStateFlow(InterventionUiState())
    val uiState: StateFlow<InterventionUiState> = _uiState.asStateFlow()

    fun setObservationReason(reason: String?, isStale: Boolean) {
        _uiState.value = _uiState.value.copy(
            stageReason = if (isStale) "Usage data stale (>30m); automatic escalation paused" else reason,
            isStale = isStale
        )
    }

    fun saveBudgets(rules: List<InterventionRuleDto>) {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(loading = true, errorMessage = null)
            when (val res = repository.saveRules(rules)) {
                is Outcome.Received -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    rules = res.value.rules
                )
                is Outcome.Unavailable -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    errorMessage = "Offline"
                )
                else -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    errorMessage = "Unable to save intervention budgets"
                )
            }
        }
    }

    fun dismissForToday(episodeId: String) {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(loading = true, errorMessage = null)
            when (repository.dismissEpisode(episodeId)) {
                is Outcome.Received -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    dismissedToday = true
                )
                else -> _uiState.value = _uiState.value.copy(
                    loading = false,
                    errorMessage = "Unable to dismiss episode"
                )
            }
        }
    }
}
