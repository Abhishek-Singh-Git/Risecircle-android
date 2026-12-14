package dev.risecircle.shell.feature.rituals

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class RitualsUiState(
    val rituals: List<RitualDto> = emptyList(),
    val loading: Boolean = false,
    val delayedSync: Boolean = false,
    val error: String? = null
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

    fun refresh() {
        _ui.update { it.copy(loading = true, error = null) }
        viewModelScope.launch(threads.io) {
            when (val out = repo.listMyRituals()) {
                is Outcome.Received -> _ui.update {
                    it.copy(rituals = out.value.rituals, loading = false, delayedSync = false)
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(loading = false, error = out.problem.detail ?: "Access denied")
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(loading = false, delayedSync = true, error = "Delayed sync — offline")
                }
                Outcome.Unknown -> _ui.update {
                    it.copy(loading = false, error = "Unable to load rituals")
                }
            }
        }
    }

    fun decide(ritualId: String, decision: String) {
        viewModelScope.launch(threads.io) {
            when (val out = repo.decideRitual(ritualId, decision)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _ui.update {
                    it.copy(error = out.problem.detail ?: "Could not update ritual")
                }
                is Outcome.Unavailable -> _ui.update { it.copy(delayedSync = true) }
                Outcome.Unknown -> _ui.update { it.copy(error = "Unexpected error") }
            }
        }
    }

    fun cancel(ritualId: String) {
        viewModelScope.launch(threads.io) {
            when (val out = repo.cancelRitual(ritualId)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _ui.update {
                    it.copy(error = out.problem.detail ?: "Could not cancel ritual")
                }
                is Outcome.Unavailable -> _ui.update { it.copy(delayedSync = true) }
                Outcome.Unknown -> _ui.update { it.copy(error = "Unexpected error") }
            }
        }
    }

    fun checkIn(occurrenceId: String) {
        viewModelScope.launch(threads.io) {
            when (val out = repo.checkIn(occurrenceId)) {
                is Outcome.Received -> refresh()
                is Outcome.Denied -> _ui.update {
                    it.copy(error = out.problem.detail ?: "Check-in closed or unavailable")
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(delayedSync = true, error = "Offline — check-in not confirmed")
                }
                Outcome.Unknown -> _ui.update { it.copy(error = "Unexpected error") }
            }
        }
    }
}
