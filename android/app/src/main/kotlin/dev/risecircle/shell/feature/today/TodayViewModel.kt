package dev.risecircle.shell.feature.today

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

data class TodayUiState(
    val loading: Boolean = false,
    val localDate: String = "",
    val instances: List<GoalInstanceDto> = emptyList(),
    val feed: List<FeedItemDto> = emptyList(),
    val pending: List<PendingLogEntry> = emptyList(),
    val error: String? = null,
    val notice: String? = null,
    val milestones: Int = 0
)

internal suspend fun queueChangedWhenIdle(
    state: StateFlow<TodayUiState>, pending: suspend () -> List<PendingLogEntry>
): Boolean {
    val shown = state.first { !it.loading }
    return shown.pending.isNotEmpty() && shown.pending != pending()
}

@HiltViewModel
class TodayViewModel @Inject constructor(
    private val repository: TodayRepository,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(TodayUiState())
    val uiState: StateFlow<TodayUiState> = _uiState.asStateFlow()

    fun refresh() = runAction()

    // Observe only while Today is resumed. Wait out a foreground write so a worker
    // finishing during that write cannot be lost behind the loading guard.
    internal suspend fun observePending() {
        repository.pendingChanges().conflate().map {
            queueChangedWhenIdle(uiState, repository::pendingLogs)
        }.catch {
            // Let the normal read path show its recoverable storage error.
            emit(true)
        }.collect { changed -> if (changed) refresh() }
    }

    private fun runAction(
        goalId: String? = null,
        action: (suspend () -> Outcome<*>)? = null
    ) {
        val before = _uiState.value
        if (before.loading) return
        _uiState.value = before.copy(loading = true, error = null, notice = null)
        viewModelScope.launch(dispatchers.io) {
            try {
                val result = action?.invoke()
                val pending = repository.pendingLogs()
                val failed = result != null && result !is Outcome.Received
                val note = when {
                    action == null -> null
                    failed && goalId != null -> "Entry unconfirmed. Check pending entries before logging again."
                    failed -> result?.issue()
                    else -> "Change confirmed."
                }
                if (result is Outcome.Denied) {
                    _uiState.value = TodayUiState(error = result.issue(), notice = if (goalId != null) note else null,
                        pending = pending, milestones = before.milestones)
                    return@launch
                }
                val today = repository.getToday()
                if (today !is Outcome.Received) {
                    _uiState.value = TodayUiState(error = today.issue(), pending = pending, notice = note,
                        milestones = before.milestones)
                    return@launch
                }
                val day = today.value
                val feed = repository.getFeed(day.localDate)
                if (feed is Outcome.Denied) {
                    _uiState.value = TodayUiState(error = feed.issue(), pending = pending,
                        notice = note, milestones = before.milestones)
                    return@launch
                }
                val kept = result is Outcome.Received && before.localDate == day.localDate &&
                    before.instances.any { it.goalId == goalId && !it.kept } &&
                    day.instances.any { it.goalId == goalId && it.kept }
                _uiState.value = TodayUiState(
                    localDate = day.localDate, instances = day.instances, pending = pending,
                    feed = (feed as? Outcome.Received)?.value?.takeIf { it.localDate == day.localDate }
                        ?.items.orEmpty(),
                    error = when {
                        feed !is Outcome.Received -> "Activity unavailable. " + feed.issue()
                        feed.value.localDate != day.localDate -> "The day changed. Refresh your activity."
                        else -> null
                    },
                    notice = if (kept) "Daily target reached." else note,
                    milestones = before.milestones + if (kept) 1 else 0
                )
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                _uiState.value = TodayUiState(error = "Couldn’t check saved entries. Refresh before adding more.")
            }
        }
    }

    fun logAmount(goalId: String, amount: Int) {
        val day = _uiState.value
        if (day.localDate.isBlank() || amount !in 1..10000 ||
            day.instances.none { it.goalId == goalId } || day.pending.any { it.goalId == goalId }) return
        runAction(goalId) { repository.logActivity(goalId, day.localDate, amount) }
    }

    internal fun retry(entry: PendingLogEntry) {
        if (entry !in _uiState.value.pending || entry.staleDateConflict || entry.localDate != _uiState.value.localDate) return
        runAction(entry.goalId) { repository.retry(entry.clientUuid) }
    }

    fun discardPending(clientUuid: String) {
        if (_uiState.value.pending.none { it.clientUuid == clientUuid }) return
        runAction { repository.discardPending(clientUuid); Outcome.Received(Unit) }
    }

    fun editLog(logId: String, amount: Int, version: Long) {
        if (amount in 1..10000) runAction { repository.patchLog(logId, amount, version) }
    }

    fun deleteLog(logId: String) = runAction { repository.deleteLog(logId) }
}
