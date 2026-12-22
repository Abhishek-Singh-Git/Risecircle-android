package dev.risecircle.shell.feature.support

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import java.util.UUID
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class SupportUiState(
    val loading: Boolean = false,
    val actions: List<SupportActionDto> = emptyList(),
    val remainingReceiveToday: Int = 3,
    val remainingSendToday: Int = 5,
    val conflictOrQuotaMessage: String? = null,
    val loaded: Boolean = false,
    val notice: String? = null,
    val sent: Int = 0
)

@HiltViewModel
class SupportViewModel @Inject constructor(
    private val repository: SupportRepository
) : ViewModel() {

    private val _uiState = MutableStateFlow(SupportUiState())
    val uiState: StateFlow<SupportUiState> = _uiState.asStateFlow()

    private var job: Job? = null
    private var pending: Pair<Triple<String, String, Int>, String>? = null

    internal fun hide() {
        job?.cancel()
        pending = null
        _uiState.value = SupportUiState()
    }

    fun refresh() {
        if (_uiState.value.loading) return
        _uiState.value = SupportUiState(loading = true, sent = _uiState.value.sent)
        job = viewModelScope.launch { reload() }
    }

    private suspend fun reload(sent: Boolean = false) {
        val count = _uiState.value.sent + if (sent) 1 else 0
        val notice = if (sent) "Nudge sent." else null
        _uiState.value = when (val res = repository.loadSupport()) {
            is Outcome.Received -> SupportUiState(
                actions = res.value.actions, loaded = true, notice = notice, sent = count,
                remainingReceiveToday = res.value.remainingNudgeReceiveToday,
                remainingSendToday = res.value.remainingNudgeSendToday
            )
            else -> SupportUiState(conflictOrQuotaMessage = res.issue(), sent = count, notice = notice)
        }
    }

    fun sendNudge(contractId: String, message: String, version: Int) {
        val current = _uiState.value
        val text = message.trim()
        if (current.loading || !current.loaded || current.remainingSendToday <= 0 ||
            text.codePointCount(0, text.length) !in 1..160 || version <= 0) return
        val draft = Triple(contractId, text, version)
        val effect = pending?.takeIf { it.first == draft }?.second ?: UUID.randomUUID().toString()
        pending = draft to effect
        _uiState.value = current.copy(loading = true, conflictOrQuotaMessage = null, notice = null)
        job = viewModelScope.launch {
            when (val res = repository.sendNudge(contractId, text, version, effect)) {
                is Outcome.Received -> {
                    pending = null
                    reload(sent = true)
                }
                is Outcome.Denied -> {
                    pending = null
                    _uiState.value = SupportUiState(conflictOrQuotaMessage = res.issue(), sent = current.sent)
                }
                else -> _uiState.value = current.copy(notice = null,
                    conflictOrQuotaMessage = "Send unconfirmed. " + res.issue())
            }
        }
    }
}
