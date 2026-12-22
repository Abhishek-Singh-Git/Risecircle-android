package dev.risecircle.shell.feature.safety

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.BlockedPrincipalItem
import dev.risecircle.shell.core.network.Outcome
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class SafetyUiState(
    val blocks: List<BlockedPrincipalItem> = emptyList(),
    val hiddenTargets: Set<String> = emptySet(),
    val busy: Boolean = false,
    val error: String? = null,
    val notice: String? = null
)

@HiltViewModel
class SafetyViewModel @Inject constructor(
    private val repository: SafetyRepository
) : ViewModel() {
    private val _ui = MutableStateFlow(SafetyUiState())
    val ui: StateFlow<SafetyUiState> = _ui.asStateFlow()

    fun refreshBlocks() {
        if (_ui.value.busy) return
        _ui.update { it.copy(blocks = emptyList(), busy = true, error = null) }
        viewModelScope.launch {
            when (val res = repository.listBlocks()) {
                is Outcome.Received -> _ui.update {
                    it.copy(
                        blocks = res.value.items,
                        hiddenTargets = res.value.items.map { item -> item.blockedPrincipalId }.toSet(),
                        busy = false
                    )
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Couldn’t verify your blocked list.")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Blocked list could not be refreshed.")
                }
            }
        }
    }

    fun report(kind: String, targetId: String, reason: String) {
        if (reason.isBlank()) {
            _ui.update { it.copy(error = "Enter a brief reason before submitting a report.") }
            return
        }
        if (_ui.value.busy) return
        _ui.update { it.copy(busy = true, error = null, notice = null) }
        viewModelScope.launch {
            when (repository.submitReport(kind, targetId, reason)) {
                is Outcome.Received -> _ui.update {
                    it.copy(busy = false, notice = "Report submitted for moderator review.")
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Couldn’t submit this report. Check your access.")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Couldn’t confirm the change. Check your connection.")
                }
            }
        }
    }

    fun block(principalId: String) {
        if (_ui.value.busy) return
        // Hide blocked content immediately in local state per D06/S17.
        _ui.update { it.copy(hiddenTargets = it.hiddenTargets + principalId, busy = true, error = null, notice = null) }
        viewModelScope.launch {
            when (repository.blockPrincipal(principalId)) {
                is Outcome.Received -> _ui.update { it.copy(busy = false, notice = "Account blocked.") }
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Block declined. Hidden here only. Check Blocked people.")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Block unconfirmed. Hidden here only. Check Blocked people when connected.")
                }
            }
        }
    }

    fun unblock(principalId: String) {
        if (_ui.value.busy) return
        _ui.update { it.copy(busy = true, error = null, notice = null) }
        viewModelScope.launch {
            when (repository.unblockPrincipal(principalId)) {
                is Outcome.Received -> {
                    _ui.update { it.copy(busy = false, notice = "Account unblocked.") }
                    refreshBlocks()
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(blocks = emptyList(), busy = false, error = "Couldn’t unblock. Refresh your list.")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Couldn’t confirm the change. Check your connection.")
                }
            }
        }
    }
}
