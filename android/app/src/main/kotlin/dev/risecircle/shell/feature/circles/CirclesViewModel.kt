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

    private var detailRead: Job? = null
    private var detailPaused = false

    // Claim the action before dispatch. A second tap must not cancel a submitted write.
    private fun beginAction(): Boolean {
        if (_ui.value.busy) return false
        _ui.update { it.copy(busy = true, error = null, conflictReloadNeeded = false) }
        return true
    }

    private fun CirclesUiState.withoutDetail() = copy(
        activeCircle = null,
        members = emptyList(),
        circleRequests = emptyList(),
        rotateSecretInput = ""
    )

    fun pauseDetail() {
        detailPaused = true
        val reading = detailRead?.isActive == true
        detailRead?.cancel()
        _ui.update { it.withoutDetail().copy(busy = it.busy && !reading) }
    }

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
        if (!_ui.value.busy) loadHub()
    }

    private fun loadHub() {
        _ui.update {
            it.copy(circles = emptyList(), myJoinRequests = emptyList(), myTransfers = emptyList(),
                busy = true, error = null, conflictReloadNeeded = false)
        }
        viewModelScope.launch {
            val cRes = repository.listCircles()
            val jRes = repository.listMyJoinRequests()
            val tRes = repository.listMyTransfers()
            _ui.update { prev ->
                prev.copy(
                    circles = (cRes as? Outcome.Received)?.value?.items ?: emptyList(),
                    myJoinRequests = (jRes as? Outcome.Received)?.value?.items ?: emptyList(),
                    myTransfers = (tRes as? Outcome.Received)?.value?.items ?: emptyList(),
                    busy = false,
                    conflictReloadNeeded = cRes !is Outcome.Received ||
                        jRes !is Outcome.Received || tRes !is Outcome.Received,
                    error = when {
                        cRes is Outcome.Unavailable || cRes is Outcome.Unknown ||
                            jRes is Outcome.Unavailable || jRes is Outcome.Unknown ||
                            tRes is Outcome.Unavailable || tRes is Outcome.Unknown ->
                            "Some circle data could not be refreshed."
                        jRes is Outcome.Denied || tRes is Outcome.Denied -> "Could not refresh pending actions."
                        cRes is Outcome.Denied -> "Couldn’t confirm your circle access."
                        else -> null
                    }
                )
            }
        }
    }

    fun createCircle() {
        if (!beginAction()) return
        val current = _ui.value
        val secret = current.createSecret
        // Clear transient secret immediately on submit.
        _ui.update { it.copy(createSecret = "", busy = true, error = null, notice = null) }
        viewModelScope.launch {
            when (val res = repository.createCircle(current.createName, current.createCapacity, secret)) {
                is Outcome.Received -> {
                    _ui.update {
                        it.copy(
                            createName = "",
                            notice = "Circle '${res.value.name}' created."
                        )
                    }
                    loadHub()
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        conflictReloadNeeded = res.status == 409,
                        error = "Couldn’t create the circle. Check the name and invitation secret."
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, conflictReloadNeeded = true,
                        error = "Couldn’t confirm the change. Reconnect and refresh before trying again.")
                }
            }
        }
    }

    fun requestJoin() {
        if (!beginAction()) return
        val current = _ui.value
        val secret = current.joinSecret
        // Clear transient secret immediately on submit.
        _ui.update { it.copy(joinSecret = "", busy = true, error = null, notice = null) }
        viewModelScope.launch {
            when (val res = repository.requestJoin(current.joinName, secret)) {
                is Outcome.Received -> {
                    _ui.update {
                        it.copy(
                            joinName = "",
                            notice = "Join request submitted."
                        )
                    }
                    loadHub()
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        conflictReloadNeeded = res.status == 409,
                        error = if (res.status == 401) {
                            "Check the circle name and invitation secret."
                        } else {
                            "Couldn’t join. Check the invitation or your pending requests."
                        }
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, conflictReloadNeeded = true,
                        error = "Couldn’t confirm the change. Reconnect and refresh before trying again.")
                }
            }
        }
    }

    fun withdrawJoinRequest(requestId: String) {
        if (!beginAction()) return
        viewModelScope.launch {
            when (val res = repository.withdrawJoinRequest(requestId)) {
                is Outcome.Received -> loadHub()
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        conflictReloadNeeded = res.status == 409,
                        error = "Couldn’t withdraw. Refresh your requests."
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, conflictReloadNeeded = true,
                        error = "Couldn’t confirm the change. Reconnect and refresh before trying again.")
                }
            }
        }
    }

    fun acceptTransfer(offerId: String) {
        if (!beginAction()) return
        viewModelScope.launch {
            when (val res = repository.acceptTransfer(offerId)) {
                is Outcome.Received -> {
                    _ui.update { it.copy(notice = "Leadership transfer accepted.") }
                    loadHub()
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(
                        busy = false,
                        conflictReloadNeeded = res.status == 409,
                        error = "This leadership offer is unavailable."
                    )
                }
                is Outcome.Unavailable, Outcome.Unknown -> _ui.update {
                    it.copy(busy = false, conflictReloadNeeded = true,
                        error = "Couldn’t confirm the change. Reconnect and refresh before trying again.")
                }
            }
        }
    }

    fun openCircle(circleId: String) {
        detailPaused = false
        if (_ui.value.membershipLost || (_ui.value.busy && detailRead?.isActive != true)) return
        loadDetail(circleId)
    }

    private fun loadDetail(circleId: String) {
        detailRead?.cancel()
        _ui.update {
            it.withoutDetail().copy(busy = !detailPaused, error = null, conflictReloadNeeded = false)
        }
        if (detailPaused) return
        detailRead = viewModelScope.launch {
            val detail = repository.getCircle(circleId)
            if (detail !is Outcome.Received || detail.value.id != circleId) {
                failDetail(detail, membershipCheck = true)
                return@launch
            }
            val circle = detail.value
            val roster = repository.listMembers(circleId)
            if (roster !is Outcome.Received) {
                failDetail(roster, membershipCheck = true)
                return@launch
            }
            val requests = if (circle.role == "leader") {
                val result = repository.listCircleRequests(circleId)
                if (result !is Outcome.Received) {
                    // A leader can be demoted between the detail and moderation reads.
                    failDetail(result)
                    return@launch
                }
                result.value.items
            } else emptyList()
            _ui.update {
                it.copy(activeCircle = circle, members = roster.value.items, circleRequests = requests, busy = false)
            }
        }
    }

    private fun failDetail(result: Outcome<*>, membershipCheck: Boolean = false, message: String? = null) {
        val status = (result as? Outcome.Denied)?.status
        val lost = status == 401 || (membershipCheck && (status == 403 || status == 404))
        _ui.update {
            it.withoutDetail().copy(
                busy = false,
                membershipLost = lost,
                conflictReloadNeeded = !lost,
                error = if (lost) null else message ?: when (status) {
                    409 -> "Circle state changed. Reload to sync."
                    null -> "Could not confirm the result. Reload before retrying."
                    else -> "Could not verify circle access. Reload to try again."
                }
            )
        }
    }

    fun decideRequest(circleId: String, requestId: String, decision: String) {
        if (!beginAction()) return
        viewModelScope.launch {
            when (val res = repository.decideJoinRequest(requestId, decision)) {
                is Outcome.Received -> loadDetail(circleId)
                else -> failDetail(res)
            }
        }
    }

    fun rotateSecret(circleId: String) {
        if (!beginAction()) return
        val secret = _ui.value.rotateSecretInput
        _ui.update { it.copy(rotateSecretInput = "", busy = true, error = null) }
        viewModelScope.launch {
            when (val res = repository.rotateSecret(circleId, secret)) {
                is Outcome.Received -> {
                    _ui.update {
                        it.copy(
                            notice = "Invitation secret changed."
                        )
                    }
                    loadDetail(circleId)
                }
                else -> failDetail(res)
            }
        }
    }

    fun removeMember(circleId: String, memberId: String) {
        if (!beginAction()) return
        viewModelScope.launch {
            when (val res = repository.removeMember(circleId, memberId)) {
                is Outcome.Received -> loadDetail(circleId)
                else -> failDetail(res)
            }
        }
    }

    fun offerTransfer(circleId: String, successorId: String) {
        if (!beginAction()) return
        viewModelScope.launch {
            when (val res = repository.offerTransfer(circleId, successorId)) {
                is Outcome.Received -> {
                    _ui.update { it.copy(notice = "Leadership transfer offer sent.") }
                    loadDetail(circleId)
                }
                else -> failDetail(res)
            }
        }
    }

    fun leaveCircle(circleId: String) {
        if (!beginAction()) return
        viewModelScope.launch {
            when (val res = repository.leaveCircle(circleId)) {
                is Outcome.Received -> _ui.update {
                    it.withoutDetail().copy(busy = false, membershipLost = true)
                }
                is Outcome.Denied -> failDetail(
                    res, message = if (res.status == 409) "Transfer leadership or disband before leaving." else null
                )
                is Outcome.Unavailable, Outcome.Unknown -> failDetail(res)
            }
        }
    }

    fun disbandCircle(circleId: String) {
        if (!beginAction()) return
        viewModelScope.launch {
            when (val res = repository.disbandCircle(circleId)) {
                is Outcome.Received -> _ui.update {
                    it.withoutDetail().copy(busy = false, membershipLost = true)
                }
                else -> failDetail(res)
            }
        }
    }
}
