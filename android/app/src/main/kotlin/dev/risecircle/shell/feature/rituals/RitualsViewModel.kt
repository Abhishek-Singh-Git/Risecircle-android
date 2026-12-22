package dev.risecircle.shell.feature.rituals

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import dev.risecircle.shell.feature.challenges.CompetitionActions
import dev.risecircle.shell.feature.challenges.RitualProposal
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class RitualsUiState(
    val rituals: List<RitualDto> = emptyList(),
    val loading: Boolean = false,
    val delayedSync: Boolean = false,
    val error: String? = null,
    val notice: String? = null
)

fun formatRitualWindow(
    startsAtUtc: String,
    organizerZone: String,
    localZone: ZoneId = ZoneId.systemDefault()
): String {
    val instant = runCatching { Instant.parse(startsAtUtc) }.getOrNull() ?: return startsAtUtc
    val fmt = DateTimeFormatter.ofPattern("MMM d, HH:mm")
    val localText = fmt.format(instant.atZone(localZone))
    val orgZoneId = runCatching { ZoneId.of(organizerZone) }.getOrDefault(localZone)
    val orgText = fmt.format(instant.atZone(orgZoneId))
    return "$localText (${localZone.id}) • Organizer: $orgText ($organizerZone)"
}

@HiltViewModel
class RitualsViewModel @Inject constructor(
    private val repo: RitualsRepository,
    private val threads: AppDispatchers
) : ViewModel() {
    private val _ui = MutableStateFlow(RitualsUiState())
    val ui: StateFlow<RitualsUiState> = _ui.asStateFlow()

    @Inject internal lateinit var actions: CompetitionActions
    private var task: Job? = null

    internal fun hide() {
        task?.cancel()
        _ui.value = RitualsUiState()
    }

    fun refresh() = perform()

    private fun perform(message: String? = null, write: (suspend () -> Outcome<*>)? = null) {
        if (_ui.value.loading) return
        _ui.value = RitualsUiState(loading = true)
        task = viewModelScope.launch {
            val result = write?.invoke()
            if (result != null && result !is Outcome.Received) {
                _ui.value = result.failure(true)
                return@launch
            }
            _ui.value = when (val out = repo.listMyRituals()) {
                is Outcome.Received -> RitualsUiState(rituals = out.value.rituals, notice = message)
                else -> out.failure(false).copy(notice = message)
            }
        }
    }

    internal fun create(circle: String, proposal: RitualProposal) {
        if (_ui.value.loading) return
        _ui.value = RitualsUiState(loading = true)
        task = viewModelScope.launch {
            _ui.value = when (val result = actions.ritual(circle, proposal)) {
                is Outcome.Received -> RitualsUiState(notice = "Ritual created. Invitations sent.")
                else -> result.failure(true)
            }
        }
    }

    fun decide(ritualId: String, decision: String) =
        perform("Participation updated.") { repo.decideRitual(ritualId, decision) }

    fun cancel(ritualId: String) = perform("Series cancelled.") { repo.cancelRitual(ritualId) }

    fun checkIn(occurrenceId: String) = perform("Checked in.") { repo.checkIn(occurrenceId) }
}

internal fun Outcome<*>.failure(write: Boolean): RitualsUiState {
    val uncertain = this is Outcome.Unavailable || this is Outcome.Unknown
    return RitualsUiState(delayedSync = uncertain,
        error = if (write && uncertain) "Action unconfirmed. Refresh before trying again." else issue())
}

internal fun OccurrenceDto.canCheckIn(now: Instant): Boolean = status == "scheduled" && !myCheckedIn &&
    runCatching { now >= Instant.parse(startsAt) && now <= Instant.parse(endsAt) }.getOrDefault(false)
