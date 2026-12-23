package dev.risecircle.shell.feature.consent

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import java.time.Instant
import java.time.temporal.ChronoUnit
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ConsentUiState(
    val loading: Boolean = false,
    val contracts: List<ContractViewDto> = emptyList(),
    val pendingRevocations: Set<String> = emptySet(),
    val hiddenPackages: List<String> = emptyList(),
    val selectedScopes: Set<String> = emptySet(),
    val error: String? = null,
    val notice: String? = null,
    val revision: Int = 0
)

// A worker can finish after the server read starts. Keep the old grant unusable
// until a subsequent authorized list reflects that withdrawal.
internal fun guardedWithdrawals(
    before: Set<String>, after: Set<String>, contracts: List<ContractViewDto>
): Set<String> = after + contracts.filter { it.id in before && it.state != "revoked" }.map { it.id }

@HiltViewModel
class ConsentViewModel @Inject constructor(
    private val repository: ConsentRepository,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(ConsentUiState())
    val uiState: StateFlow<ConsentUiState> = _uiState.asStateFlow()

    private var work: Job? = null

    internal fun hide() {
        work?.cancel()
        _uiState.value = ConsentUiState()
    }

    fun refresh() = perform()

    internal suspend fun observeWithdrawals() {
        repository.withdrawalChanges().conflate().map {
            val displayed = uiState.first { !it.loading }
            displayed.pendingRevocations != repository.pendingRevocations()
        }.catch {
            emit(true)
        }.collect { changed -> if (changed) refresh() }
    }

    private fun perform(
        revoke: String? = null,
        success: String = "Agreement updated.",
        write: (suspend () -> Outcome<*>)? = null
    ) {
        val old = _uiState.value
        if (old.loading) return
        _uiState.value = old.copy(loading = true, error = null, notice = null,
            pendingRevocations = if (revoke == null) old.pendingRevocations else old.pendingRevocations + revoke)
        work = viewModelScope.launch {
            try {
                val actor = repository.actorId() ?: run {
                    _uiState.value = ConsentUiState(error = "Sign in again.")
                    return@launch
                }
                val result = write?.invoke()
                val failed = result != null && result !is Outcome.Received
                val revision = old.revision + if (!failed && write != null) 1 else 0
                val message = when {
                    write == null -> null
                    !failed -> success
                    revoke != null -> "Withdrawal pending. Access may continue until the server confirms."
                    else -> null
                }
                val hidden = (result as? Outcome.Received<*>)?.value as? HiddenAppsResponseDto
                if (hidden != null) {
                    _uiState.value = ConsentUiState(hiddenPackages = hidden.packages,
                        revision = revision, notice = message)
                    return@launch
                }
                val pending = repository.pendingRevocations()
                if (failed && (result as? Outcome.Denied)?.status != 409) {
                    _uiState.value = ConsentUiState(error = result?.issue(), pendingRevocations = pending,
                        notice = message, revision = revision)
                    return@launch
                }
                when (val list = repository.listContracts()) {
                    is Outcome.Received -> {
                        repository.reconcile(list.value.items, actor)
                        _uiState.value = ConsentUiState(
                            contracts = list.value.items.filter { actor == it.doerId || actor == it.helperId },
                            pendingRevocations = guardedWithdrawals(
                                pending, repository.pendingRevocations(), list.value.items
                            ),
                            selectedScopes = if (write == null) old.selectedScopes else emptySet(),
                            hiddenPackages = old.hiddenPackages,
                            revision = revision, notice = message,
                            error = if (failed) "Agreement changed. Review the latest version." else null
                        )
                    }
                    else -> _uiState.value = ConsentUiState(error = list.issue(), pendingRevocations = pending,
                        revision = revision, notice = message)
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                _uiState.value = ConsentUiState(error = "Couldn’t confirm the change. Check your agreements again.",
                    pendingRevocations = _uiState.value.pendingRevocations)
            }
        }
    }

    fun toggleScope(scope: String) {
        if (scope !in allowedSupportScopes || _uiState.value.loading) return
        _uiState.update { state ->
            state.copy(selectedScopes = if (scope in state.selectedScopes) state.selectedScopes - scope
                else state.selectedScopes + scope)
        }
    }

    internal fun resetChoices() = _uiState.update { it.copy(selectedScopes = emptySet()) }

    internal fun offer(circle: String, helper: String, expiresAt: String, replace: ContractViewDto?) {
        val state = _uiState.value
        val scopes = state.selectedScopes.sorted()
        if (helper.isBlank() || scopes.isEmpty() || scopes.any { it !in allowedSupportScopes }) return
        if (replace != null && (replace !in state.contracts || replace.circleId != circle ||
            replace.helperId != helper || replace.doerId != repository.actorId() ||
            replace.id in state.pendingRevocations)) return
        perform(success = "Offer sent. The helper needs to accept this version.") {
            if (replace == null) repository.offerContract(circle,
                ContractCreateRequestDto(helper, scopes, expiresAt = expiresAt))
            else repository.replaceContract(replace.id,
                ContractReplaceRequestDto(replace.version, scopes, expiresAt = expiresAt))
        }
    }

    fun accept(contractId: String, version: Long) {
        val current = _uiState.value
        val contract = current.contracts.find { it.id == contractId && it.version == version } ?: return
        if (contract.helperId != repository.actorId() || contract.state != "pending" ||
            !contract.supported() || contractId in current.pendingRevocations) return
        perform(success = "Version $version accepted.") { repository.acceptContract(contractId, version) }
    }

    fun decline(contractId: String, version: Long) =
        perform(success = "Offer declined.") { repository.declineContract(contractId, version) }

    fun revoke(contractId: String) = perform(contractId, "Withdrawal confirmed.") {
        repository.revokeContract(contractId)
    }

    fun updateHiddenApps(packages: List<String>) = perform(success = "Hidden app list saved.") {
        repository.putHiddenApps(packages)
    }
}

internal val allowedSupportScopes = mapOf(
    "reminder" to "Reminders", "nudge" to "Personal nudges", "partner_alert" to "Partner alerts"
)

internal fun ContractViewDto.supported(): Boolean = conditions == null && scopes.values.any { it } &&
    scopes.all { (key, enabled) ->
        key in allowedSupportScopes || (!enabled && key in unavailableScopes)
    }

private val unavailableScopes = setOf("total", "named_app", "last_used", "unlock_indicator", "active_indicator", "timeout")

internal fun expiryFor(now: Instant, days: Int): String? =
    if (days in 1..30) now.plus(days.toLong(), ChronoUnit.DAYS).toString() else null
