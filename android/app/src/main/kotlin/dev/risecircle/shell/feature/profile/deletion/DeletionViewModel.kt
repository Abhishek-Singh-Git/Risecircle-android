package dev.risecircle.shell.feature.profile.deletion

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class DeletionUiState(
    val loadingImpact: Boolean = false,
    val submitting: Boolean = false,
    val checkingStatus: Boolean = false,
    val impact: DeletionImpactDto? = null,
    val password: String = "",
    val confirmedIrreversible: Boolean = false,
    val receipt: DeletionReceiptDto? = null,
    val notice: String? = null,
    val error: String? = null
)

@HiltViewModel
class DeletionViewModel @Inject constructor(
    private val repository: DeletionRepository
) : ViewModel() {
    private val _ui = MutableStateFlow(DeletionUiState())
    val ui: StateFlow<DeletionUiState> = _ui.asStateFlow()

    fun loadImpact() {
        val current = _ui.value
        if (current.loadingImpact || current.submitting || current.receipt != null) return
        _ui.update { it.copy(loadingImpact = true, error = null) }
        viewModelScope.launch {
            when (val res = repository.fetchImpact()) {
                is Outcome.Received -> _ui.update {
                    it.copy(loadingImpact = false, impact = res.value, error = null)
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        loadingImpact = false,
                        error = "Could not load deletion details (${res.problem.name.lowercase().replace('_', ' ')})."
                    )
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(
                        loadingImpact = false,
                        error = "Offline or server unavailable. Reconnect to check deletion eligibility."
                    )
                }
                Outcome.Unknown -> _ui.update {
                    it.copy(
                        loadingImpact = false,
                        error = "Could not confirm deletion eligibility right now. Please try again."
                    )
                }
            }
        }
    }

    fun updatePassword(value: String) {
        _ui.update { it.copy(password = value, error = null) }
    }

    fun updateConfirmed(checked: Boolean) {
        _ui.update { it.copy(confirmedIrreversible = checked, error = null) }
    }

    fun clearSecrets() {
        _ui.update { it.copy(password = "") }
    }

    fun submitDeletion() {
        val current = _ui.value
        if (current.submitting || current.loadingImpact || current.receipt != null) return
        val impact = current.impact
        if (impact == null || !impact.canDelete || impact.ownedCircles.isNotEmpty()) {
            _ui.update {
                it.copy(
                    error = "Transfer ownership or disband active circles before deleting your account."
                )
            }
            return
        }
        if (current.password.isEmpty()) {
            _ui.update { it.copy(error = "Enter your current password to confirm.") }
            return
        }
        if (!current.confirmedIrreversible) {
            _ui.update { it.copy(error = "Confirm that deletion is permanent and irreversible.") }
            return
        }

        val passwordSnapshot = current.password
        _ui.update { it.copy(submitting = true, password = "", error = null, notice = null) }
        viewModelScope.launch {
            when (val res = repository.submitDeletion(passwordSnapshot)) {
                is Outcome.Received -> _ui.update {
                    it.copy(
                        submitting = false,
                        password = "",
                        receipt = res.value,
                        notice = "Deletion accepted. Your session and local device data have been cleared.",
                        error = null
                    )
                }
                is Outcome.Denied -> {
                    if (res.status == 409) {
                        _ui.update {
                            it.copy(
                                submitting = false,
                                password = "",
                                error = "You still lead active circles. Transfer ownership or disband them first."
                            )
                        }
                        loadImpact()
                    } else if (res.status == 401) {
                        _ui.update {
                            it.copy(
                                submitting = false,
                                password = "",
                                error = "Password could not be verified. Your account was not deleted."
                            )
                        }
                    } else {
                        _ui.update {
                            it.copy(
                                submitting = false,
                                password = "",
                                error = "Deletion request rejected (${res.problem.name.lowercase().replace('_', ' ')}). Your account was not deleted."
                            )
                        }
                    }
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(
                        submitting = false,
                        password = "",
                        error = "Offline or server unavailable. Your account was NOT deleted. Reconnect and try again."
                    )
                }
                Outcome.Unknown -> _ui.update {
                    it.copy(
                        submitting = false,
                        password = "",
                        error = "Connection lost before confirmation. Deletion status is unknown; verify before retrying."
                    )
                }
            }
        }
    }

    fun checkStatus() {
        val current = _ui.value
        val existing = current.receipt ?: return
        val token = existing.receiptToken ?: return
        if (current.checkingStatus) return
        _ui.update { it.copy(checkingStatus = true, error = null) }
        viewModelScope.launch {
            when (val res = repository.checkErasureStatus(token)) {
                is Outcome.Received -> _ui.update {
                    it.copy(
                        checkingStatus = false,
                        receipt = res.value.copy(receiptToken = token),
                        notice = "Erasure status updated: ${res.value.status}.",
                        error = null
                    )
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        checkingStatus = false,
                        error = "Receipt status unavailable (${res.problem.name.lowercase().replace('_', ' ')})."
                    )
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(
                        checkingStatus = false,
                        error = "Offline or server unavailable. Could not refresh erasure status."
                    )
                }
                Outcome.Unknown -> _ui.update {
                    it.copy(
                        checkingStatus = false,
                        error = "Could not confirm erasure status right now. Try again shortly."
                    )
                }
            }
        }
    }
}
