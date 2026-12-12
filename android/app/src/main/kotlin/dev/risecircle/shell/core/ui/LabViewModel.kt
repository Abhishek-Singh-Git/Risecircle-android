package dev.risecircle.shell.core.ui

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.concurrency.Clock
import java.time.Instant
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

sealed interface CheckState {
    data object Loading : CheckState
    data class Ready(val checkedAt: Instant) : CheckState
    data object Error : CheckState
}

data class LabState(
    val draft: String,
    val key: Int = 0,
    val starts: Int = 0,
    val check: CheckState = CheckState.Loading
)

sealed interface LabAction {
    data class Edit(val value: String) : LabAction
    data object Retry : LabAction
}

@HiltViewModel
class LabViewModel @Inject constructor(
    private val saved: SavedStateHandle,
    private val clock: Clock,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val mutable = MutableStateFlow(LabState(saved.get<String>(DRAFT).orEmpty()))
    val state = mutable.asStateFlow()
    private var startedKey: Int? = null
    private var job: Job? = null

    fun accept(action: LabAction) {
        when (action) {
            is LabAction.Edit -> {
                val text = action.value.take(120)
                saved[DRAFT] = text
                mutable.update { it.copy(draft = text) }
            }
            LabAction.Retry -> {
                job?.cancel()
                mutable.update { it.copy(key = it.key + 1, check = CheckState.Loading) }
            }
        }
    }

    // Called on Main. The navigation entry owns the job across configuration changes.
    fun startOnce(key: Int) {
        if (key != state.value.key || key == startedKey) return
        startedKey = key
        mutable.update { it.copy(starts = it.starts + 1) }
        job = viewModelScope.launch(dispatchers.main) {
            val result = try {
                withContext(dispatchers.default) { CheckState.Ready(clock.now()) }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                CheckState.Error
            }
            mutable.update { if (it.key == key) it.copy(check = result) else it }
        }
    }

    private companion object {
        const val DRAFT = "diagnostic_draft"
    }
}
