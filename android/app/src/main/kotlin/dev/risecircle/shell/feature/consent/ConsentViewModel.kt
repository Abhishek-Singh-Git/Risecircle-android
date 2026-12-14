package dev.risecircle.shell.feature.consent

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

data class ConsentUiState(
    val loading: Boolean = false,
    val contracts: List<ContractViewDto> = emptyList(),
    val pendingRevocations: Set<String> = emptySet(),
    val hiddenPackages: List<String> = emptyList(),
    val selectedScopes: Set<String> = emptySet(),
    val error: String? = null
)

@HiltViewModel
class ConsentViewModel @Inject constructor(
    private val repository: ConsentRepository,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(ConsentUiState())
    val uiState: StateFlow<ConsentUiState> = _uiState.asStateFlow()

    fun refresh() {
        _uiState.update { it.copy(loading = true, error = null) }
        viewModelScope.launch(dispatchers.io) {
            val pending = repository.pendingRevocations()
            when (val outcome = repository.listContracts()) {
                is Outcome.Received -> _uiState.update {
                    it.copy(
                        loading = false,
                        contracts = outcome.value.items,
                        pendingRevocations = pending,
                        error = null
                    )
                }
                is Outcome.Denied -> _uiState.update {
                    it.copy(loading = false, pendingRevocations = pending, error = outcome.problem.name)
                }
                is Outcome.Unavailable -> _uiState.update {
                    it.copy(loading = false, pendingRevocations = pending, error = "Offline")
                }
                Outcome.Unknown -> _uiState.update {
                    it.copy(loading = false, pendingRevocations = pending, error = "Unexpected error")
                }
            }
        }
    }

    fun toggleScope(scope: String) {
        _uiState.update { state ->
            val next = if (scope in state.selectedScopes) {
                state.selectedScopes - scope
            } else {
                state.selectedScopes + scope
            }
            state.copy(selectedScopes = next)
        }
    }

    fun accept(contractId: String, version: Long) {
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.acceptContract(contractId, version)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> {
                    if (outcome.status == 409) refresh()
                    _uiState.update { it.copy(error = outcome.problem.name) }
                }
                is Outcome.Unavailable -> _uiState.update { it.copy(error = "Offline") }
                Outcome.Unknown -> _uiState.update { it.copy(error = "Unexpected error") }
            }
        }
    }

    fun decline(contractId: String, version: Long) {
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.declineContract(contractId, version)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _uiState.update { it.copy(error = outcome.problem.name) }
                is Outcome.Unavailable -> _uiState.update { it.copy(error = "Offline") }
                Outcome.Unknown -> _uiState.update { it.copy(error = "Unexpected error") }
            }
        }
    }

    fun revoke(contractId: String) {
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.revokeContract(contractId)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _uiState.update { it.copy(error = outcome.problem.name) }
                is Outcome.Unavailable, Outcome.Unknown -> {
                    val pending = repository.pendingRevocations()
                    _uiState.update {
                        it.copy(
                            pendingRevocations = pending,
                            error = "Offline: revocation queued for priority retry"
                        )
                    }
                }
            }
        }
    }

    fun updateHiddenApps(packages: List<String>) {
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.putHiddenApps(packages)) {
                is Outcome.Received -> _uiState.update {
                    it.copy(hiddenPackages = outcome.value.packages, error = null)
                }
                is Outcome.Denied -> _uiState.update { it.copy(error = outcome.problem.name) }
                is Outcome.Unavailable -> _uiState.update { it.copy(error = "Offline") }
                Outcome.Unknown -> _uiState.update { it.copy(error = "Unexpected error") }
            }
        }
    }
}
