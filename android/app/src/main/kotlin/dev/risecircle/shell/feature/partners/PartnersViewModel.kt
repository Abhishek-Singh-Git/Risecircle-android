package dev.risecircle.shell.feature.partners

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import dev.risecircle.shell.feature.today.TodayRepository
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class PartnersUiState(
    val loading: Boolean = false,
    val assignments: List<PartnerAssignmentViewDto> = emptyList(),
    val error: String? = null,
    val notice: String? = null,
    val revision: Int = 0,
    val localDate: String = ""
)

@HiltViewModel
class PartnersViewModel @Inject constructor(
    private val repository: PartnersRepository,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(PartnersUiState())
    val uiState: StateFlow<PartnersUiState> = _uiState.asStateFlow()

    @Inject lateinit var today: TodayRepository

    private var operation: Job? = null

    internal fun hide() {
        operation?.cancel()
        _uiState.value = PartnersUiState()
    }

    fun refresh() = perform()

    private fun perform(message: String = "Saved.", write: (suspend () -> Outcome<*>)? = null) {
        val before = _uiState.value
        if (before.loading) return
        _uiState.value = before.copy(loading = true, error = null, notice = null)
        operation = viewModelScope.launch {
            val result = write?.invoke()
            if (result != null && result !is Outcome.Received) {
                _uiState.value = if (result is Outcome.Denied) PartnersUiState(error = result.issue(),
                    revision = before.revision) else before.copy(error = result.issue(), notice = null)
                return@launch
            }
            val revision = before.revision + if (write == null) 0 else 1
            val notice = message.takeIf { write != null }
            val day = today.getToday()
            if (day !is Outcome.Received) {
                _uiState.value = PartnersUiState(error = day.issue(), notice = notice, revision = revision)
                return@launch
            }
            _uiState.value = when (val response = repository.listAssignments()) {
                is Outcome.Received -> PartnersUiState(assignments = response.value.items, notice = notice,
                    localDate = day.value.localDate, revision = revision)
                else -> PartnersUiState(error = response.issue(), notice = notice, revision = revision)
            }
        }
    }

    fun setAvailability(circleId: String, date: String, available: Boolean) =
        perform(if (available) "Available on $date." else "Unavailable on $date.") {
            repository.setAvailability(circleId, date, available)
        }
}
