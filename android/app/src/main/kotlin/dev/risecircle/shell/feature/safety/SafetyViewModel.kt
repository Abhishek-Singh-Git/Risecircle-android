package dev.risecircle.shell.feature.safety

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.BlockedPrincipalItem
import dev.risecircle.shell.core.network.Outcome
import javax.inject.Inject
import kotlinx.coroutines.Job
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

    private var activeJob: Job? = null

    fun refreshBlocks() {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null) }
            when (val res = repository.listBlocks()) {
                is Outcome.Received -> _ui.update {
                    it.copy(
                        blocks = res.value.items,
                        hiddenTargets = res.value.items.map { item -> item.blockedPrincipalId }.toSet(),
                        busy = false
                    )
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Unable to load blocked people (${res.problem.name}).")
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
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null, notice = null) }
            when (val res = repository.submitReport(kind, targetId, reason)) {
                is Outcome.Received -> _ui.update {
                    it.copy(busy = false, notice = "Report submitted for moderator review.")
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Report rejected (${res.problem.name}).")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun block(principalId: String) {
        // Hide blocked content immediately in local state per D06/S17.
        _ui.update { it.copy(hiddenTargets = it.hiddenTargets + principalId, busy = true, error = null) }
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            when (val res = repository.blockPrincipal(principalId)) {
                is Outcome.Received -> refreshBlocks()
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Block failed (${res.problem.name}).")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Safety block pending retry.")
                }
            }
        }
    }

    fun unblock(principalId: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null) }
            when (val res = repository.unblockPrincipal(principalId)) {
                is Outcome.Received -> refreshBlocks()
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Unblock failed (${res.problem.name}).")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }
}
