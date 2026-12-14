package dev.risecircle.shell.feature.circles

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.CircleJoinRequestItem
import dev.risecircle.shell.core.network.CircleView
import dev.risecircle.shell.core.network.JoinRequestView
import dev.risecircle.shell.core.network.MemberView
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.TransferOfferView
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** In-memory only state for circle management. Secrets are cleared immediately after submit. */
data class CirclesUiState(
    val circles: List<CircleView> = emptyList(),
    val myJoinRequests: List<JoinRequestView> = emptyList(),
    val myTransfers: List<TransferOfferView> = emptyList(),
    val activeCircle: CircleView? = null,
    val members: List<MemberView> = emptyList(),
    val circleRequests: List<CircleJoinRequestItem> = emptyList(),
    val createName: String = "",
    val createCapacity: Int = 6,
    val createSecret: String = "",
    val joinName: String = "",
    val joinSecret: String = "",
    val rotateSecretInput: String = "",
    val busy: Boolean = false,
    val conflictReloadNeeded: Boolean = false,
    val membershipLost: Boolean = false,
    val error: String? = null,
    val notice: String? = null
)

@HiltViewModel
class CirclesViewModel @Inject constructor(
    private val repository: CirclesRepository
) : ViewModel() {
    private val _ui = MutableStateFlow(CirclesUiState())
    val ui: StateFlow<CirclesUiState> = _ui.asStateFlow()

    private var activeJob: Job? = null

    fun updateCreateName(value: String) = _ui.update { it.copy(createName = value, error = null) }
    fun updateCreateCapacity(value: Int) =
        _ui.update { it.copy(createCapacity = value.coerceIn(2, 20), error = null) }
    fun updateCreateSecret(value: String) = _ui.update { it.copy(createSecret = value, error = null) }
    fun updateJoinName(value: String) = _ui.update { it.copy(joinName = value, error = null) }
    fun updateJoinSecret(value: String) = _ui.update { it.copy(joinSecret = value, error = null) }
    fun updateRotateSecret(value: String) =
        _ui.update { it.copy(rotateSecretInput = value, error = null) }

    fun consumeMembershipLost() = _ui.update { it.copy(membershipLost = false) }

    fun refreshHub() {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null, conflictReloadNeeded = false) }
            val cRes = repository.listCircles()
            val jRes = repository.listMyJoinRequests()
            val tRes = repository.listMyTransfers()
            _ui.update { prev ->
                prev.copy(
                    circles = (cRes as? Outcome.Received)?.value?.items ?: prev.circles,
                    myJoinRequests = (jRes as? Outcome.Received)?.value?.items ?: prev.myJoinRequests,
                    myTransfers = (tRes as? Outcome.Received)?.value?.items ?: prev.myTransfers,
                    busy = false,
                    error = when {
                        cRes is Outcome.Unavailable || cRes is Outcome.Unknown ||
                            jRes is Outcome.Unavailable || jRes is Outcome.Unknown ||
                            tRes is Outcome.Unavailable || tRes is Outcome.Unknown ->
                            "Offline. Showing last known circle state."
                        cRes is Outcome.Denied -> "Unable to refresh circles (${cRes.problem.name})."
                        else -> null
                    }
                )
            }
        }
    }

    fun createCircle() {
        val current = _ui.value
        val secret = current.createSecret
        // Clear transient secret immediately on submit.
        _ui.update { it.copy(createSecret = "", busy = true, error = null, notice = null) }
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            when (val res = repository.createCircle(current.createName, current.createCapacity, secret)) {
                is Outcome.Received -> {
                    _ui.update {
                        it.copy(
                            createName = "",
                            notice = "Circle '${res.value.name}' created.",
                            busy = false
                        )
                    }
                    refreshHub()
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Could not create circle (${res.problem.name}).")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun requestJoin() {
        val current = _ui.value
        val secret = current.joinSecret
        // Clear transient secret immediately on submit.
        _ui.update { it.copy(joinSecret = "", busy = true, error = null, notice = null) }
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            when (val res = repository.requestJoin(current.joinName, secret)) {
                is Outcome.Received -> {
                    _ui.update {
                        it.copy(
                            joinName = "",
                            notice = "Join request submitted.",
                            busy = false
                        )
                    }
                    refreshHub()
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        error = if (res.status == 401) {
                            "Check the circle name and invitation secret."
                        } else {
                            "Join request rejected (${res.problem.name})."
                        }
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun withdrawJoinRequest(requestId: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null) }
            when (val res = repository.withdrawJoinRequest(requestId)) {
                is Outcome.Received -> refreshHub()
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Could not withdraw (${res.problem.name}).")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun acceptTransfer(offerId: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null, conflictReloadNeeded = false) }
            when (val res = repository.acceptTransfer(offerId)) {
                is Outcome.Received -> {
                    _ui.update { it.copy(notice = "Leadership transfer accepted.") }
                    refreshHub()
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        conflictReloadNeeded = res.status == 409,
                        error = "Transfer unavailable (${res.problem.name})."
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun openCircle(circleId: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update {
                it.copy(busy = true, error = null, conflictReloadNeeded = false, membershipLost = false)
            }
            val cRes = repository.getCircle(circleId)
            if (cRes is Outcome.Denied && (cRes.status == 404 || cRes.status == 403)) {
                _ui.update {
                    it.copy(
                        activeCircle = null,
                        members = emptyList(),
                        circleRequests = emptyList(),
                        busy = false,
                        membershipLost = true
                    )
                }
                return@launch
            }
            val circle = (cRes as? Outcome.Received)?.value
            val mRes = repository.listMembers(circleId)
            val rRes = if (circle?.role == "leader") repository.listCircleRequests(circleId) else null
            _ui.update { prev ->
                prev.copy(
                    activeCircle = circle ?: prev.activeCircle,
                    members = (mRes as? Outcome.Received)?.value?.items ?: emptyList(),
                    circleRequests = (rRes as? Outcome.Received)?.value?.items ?: emptyList(),
                    busy = false,
                    error = if (
                        cRes is Outcome.Unavailable || cRes is Outcome.Unknown ||
                        mRes is Outcome.Unavailable || mRes is Outcome.Unknown
                    ) {
                        "Offline. Showing cached circle details."
                    } else null
                )
            }
        }
    }

    fun decideRequest(circleId: String, requestId: String, decision: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null, conflictReloadNeeded = false) }
            when (val res = repository.decideJoinRequest(requestId, decision)) {
                is Outcome.Received -> openCircle(circleId)
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        conflictReloadNeeded = res.status == 409,
                        error = if (res.status == 409) {
                            "Circle state changed (capacity full or request expired). Reload to sync."
                        } else {
                            "Decision failed (${res.problem.name})."
                        }
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun rotateSecret(circleId: String) {
        val secret = _ui.value.rotateSecretInput
        _ui.update { it.copy(rotateSecretInput = "", busy = true, error = null) }
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            when (val res = repository.rotateSecret(circleId, secret)) {
                is Outcome.Received -> {
                    _ui.update {
                        it.copy(
                            notice = "Invitation secret rotated (gen ${res.value.inviteGeneration})."
                        )
                    }
                    openCircle(circleId)
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Rotation failed (${res.problem.name}).")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun removeMember(circleId: String, memberId: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null) }
            when (val res = repository.removeMember(circleId, memberId)) {
                is Outcome.Received -> openCircle(circleId)
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        conflictReloadNeeded = res.status == 409,
                        error = "Remove failed (${res.problem.name})."
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun offerTransfer(circleId: String, successorId: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null) }
            when (val res = repository.offerTransfer(circleId, successorId)) {
                is Outcome.Received -> {
                    _ui.update { it.copy(busy = false, notice = "Leadership transfer offer sent.") }
                    openCircle(circleId)
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        conflictReloadNeeded = res.status == 409,
                        error = "Transfer offer failed (${res.problem.name})."
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun leaveCircle(circleId: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null) }
            when (val res = repository.leaveCircle(circleId)) {
                is Outcome.Received -> _ui.update {
                    it.copy(
                        activeCircle = null,
                        members = emptyList(),
                        circleRequests = emptyList(),
                        busy = false,
                        membershipLost = true
                    )
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        error = if (res.status == 409) {
                            "Transfer leadership or disband before leaving."
                        } else {
                            "Leave failed (${res.problem.name})."
                        }
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }

    fun disbandCircle(circleId: String) {
        activeJob?.cancel()
        activeJob = viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null) }
            when (val res = repository.disbandCircle(circleId)) {
                is Outcome.Received -> _ui.update {
                    it.copy(
                        activeCircle = null,
                        members = emptyList(),
                        circleRequests = emptyList(),
                        busy = false,
                        membershipLost = true
                    )
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(busy = false, error = "Disband failed (${res.problem.name}).")
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, error = "Offline. Retry when connected.")
                }
            }
        }
    }
}
