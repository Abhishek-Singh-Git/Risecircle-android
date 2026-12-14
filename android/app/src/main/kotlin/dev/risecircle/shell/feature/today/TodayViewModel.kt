package dev.risecircle.shell.feature.today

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

data class TodayUiState(
    val loading: Boolean = false,
    val localDate: String = "",
    val instances: List<GoalInstanceDto> = emptyList(),
    val feed: List<FeedItemDto> = emptyList(),
    val pending: List<PendingLogEntry> = emptyList(),
    val error: String? = null
)

@HiltViewModel
class TodayViewModel @Inject constructor(
    private val repository: TodayRepository,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(TodayUiState())
    val uiState: StateFlow<TodayUiState> = _uiState.asStateFlow()

    fun refresh() {
        _uiState.update { it.copy(loading = true, error = null) }
        viewModelScope.launch(dispatchers.io) {
            val pending = repository.pendingLogs()
            val today = repository.getToday()
            val feed = repository.getFeed()
            when (today) {
                is Outcome.Received -> _uiState.update {
                    it.copy(
                        loading = false,
                        localDate = today.value.localDate,
                        instances = today.value.instances,
                        feed = (feed as? Outcome.Received)?.value?.items ?: it.feed,
                        pending = pending,
                        error = null
                    )
                }
                is Outcome.Denied -> _uiState.update {
                    it.copy(loading = false, pending = pending, error = today.problem.name)
                }
                is Outcome.Unavailable -> _uiState.update {
                    it.copy(loading = false, pending = pending, error = "Offline")
                }
                Outcome.Unknown -> _uiState.update {
                    it.copy(loading = false, pending = pending, error = "Unexpected error")
                }
            }
        }
    }

    fun logAmount(goalId: String, amount: Int) {
        val date = _uiState.value.localDate
        if (date.isBlank() || amount !in 1..10000) return
        viewModelScope.launch(dispatchers.io) {
            repository.logActivity(goalId, date, amount)
            refresh()
        }
    }

    fun discardPending(clientUuid: String) {
        viewModelScope.launch(dispatchers.io) {
            repository.discardPending(clientUuid)
            refresh()
        }
    }

    fun editLog(logId: String, amount: Int, version: Long) {
        viewModelScope.launch(dispatchers.io) {
            repository.patchLog(logId, amount, version)
            refresh()
        }
    }

    fun deleteLog(logId: String) {
        viewModelScope.launch(dispatchers.io) {
            repository.deleteLog(logId)
            refresh()
        }
    }
}
