package dev.risecircle.shell.feature.partners

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class PartnersUiState(
    val loading: Boolean = false,
    val assignments: List<PartnerAssignmentViewDto> = emptyList(),
    val error: String? = null
)

@HiltViewModel
class PartnersViewModel @Inject constructor(
    private val repository: PartnersRepository,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(PartnersUiState())
    val uiState: StateFlow<PartnersUiState> = _uiState.asStateFlow()

    fun refresh() {
        _uiState.update { it.copy(loading = true, error = null) }
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.listAssignments()) {
                is Outcome.Received -> _uiState.update {
                    it.copy(loading = false, assignments = outcome.value.items, error = null)
                }
                is Outcome.Denied -> _uiState.update {
                    it.copy(loading = false, error = outcome.problem.name)
                }
                is Outcome.Unavailable -> _uiState.update {
                    it.copy(loading = false, error = "Offline")
                }
                Outcome.Unknown -> _uiState.update {
                    it.copy(loading = false, error = "Unexpected error")
                }
            }
        }
    }

    fun setAvailability(circleId: String, date: String, available: Boolean) {
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.setAvailability(circleId, date, available)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _uiState.update { it.copy(error = outcome.problem.name) }
                is Outcome.Unavailable -> _uiState.update { it.copy(error = "Offline") }
                Outcome.Unknown -> _uiState.update { it.copy(error = "Unexpected error") }
            }
        }
    }
}
