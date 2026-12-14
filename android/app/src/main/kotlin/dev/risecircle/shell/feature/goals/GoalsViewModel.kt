package dev.risecircle.shell.feature.goals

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

data class GoalsUiState(
    val loading: Boolean = false,
    val goals: List<GoalViewDto> = emptyList(),
    val error: String? = null
)

@HiltViewModel
class GoalsViewModel @Inject constructor(
    private val repository: GoalsRepository,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(GoalsUiState())
    val uiState: StateFlow<GoalsUiState> = _uiState.asStateFlow()

    fun refresh() {
        _uiState.update { it.copy(loading = true, error = null) }
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.listGoals()) {
                is Outcome.Received -> _uiState.update {
                    it.copy(loading = false, goals = outcome.value.items, error = null)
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

    fun create(title: String, target: Int, unit: String) {
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.createGoal(title.trim(), target, unit)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _uiState.update { it.copy(error = outcome.problem.name) }
                is Outcome.Unavailable -> _uiState.update { it.copy(error = "Offline") }
                Outcome.Unknown -> _uiState.update { it.copy(error = "Unexpected error") }
            }
        }
    }

    fun update(goalId: String, title: String?, target: Int?, version: Long) {
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.updateGoal(goalId, title?.trim(), target, version)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _uiState.update { it.copy(error = outcome.problem.name) }
                is Outcome.Unavailable -> _uiState.update { it.copy(error = "Offline") }
                Outcome.Unknown -> _uiState.update { it.copy(error = "Unexpected error") }
            }
        }
    }

    fun delete(goalId: String) {
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.deleteGoal(goalId)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _uiState.update { it.copy(error = outcome.problem.name) }
                is Outcome.Unavailable -> _uiState.update { it.copy(error = "Offline") }
                Outcome.Unknown -> _uiState.update { it.copy(error = "Unexpected error") }
            }
        }
    }
}
