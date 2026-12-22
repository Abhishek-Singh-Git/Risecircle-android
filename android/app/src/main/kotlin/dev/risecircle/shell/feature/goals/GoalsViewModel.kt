package dev.risecircle.shell.feature.goals

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class GoalsUiState(
    val loading: Boolean = false,
    val goals: List<GoalViewDto> = emptyList(),
    val error: String? = null,
    val notice: String? = null,
    val revision: Int = 0
)

@HiltViewModel
class GoalsViewModel @Inject constructor(
    private val repository: GoalsRepository,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(GoalsUiState())
    val uiState: StateFlow<GoalsUiState> = _uiState.asStateFlow()

    fun refresh() = perform()

    private fun perform(message: String = "Saved.", write: (suspend () -> Outcome<*>)? = null) {
        val before = _uiState.value
        if (before.loading) return
        _uiState.value = before.copy(loading = true, error = null, notice = null)
        viewModelScope.launch(dispatchers.io) {
            val result = write?.invoke()
            if (result != null && result !is Outcome.Received) {
                _uiState.value = if (result is Outcome.Denied) GoalsUiState(error = result.issue(),
                    revision = before.revision) else before.copy(error = result.issue(), notice = null)
                return@launch
            }
            val revision = before.revision + if (write == null) 0 else 1
            val notice = message.takeIf { write != null }
            _uiState.value = when (val response = repository.listGoals()) {
                is Outcome.Received -> GoalsUiState(goals = response.value.items, notice = notice, revision = revision)
                else -> GoalsUiState(error = response.issue(), notice = notice, revision = revision)
            }
        }
    }

    fun create(title: String, target: Int, unit: String) {
        if (validTitle(title) && target in 1..10000 && unit in setOf("count", "minutes")) {
            perform { repository.createGoal(title.trim(), target, unit) }
        }
    }

    fun update(goalId: String, title: String?, target: Int?, version: Long) {
        if (title != null && !validTitle(title) || target != null && target !in 1..10000) return
        perform { repository.updateGoal(goalId, title?.trim(), target, version) }
    }

    fun delete(goalId: String) = perform { repository.deleteGoal(goalId) }
}

internal fun validTitle(value: String): Boolean = value.trim().let { it.codePointCount(0, it.length) in 1..100 }
