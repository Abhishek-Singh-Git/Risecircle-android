package dev.risecircle.shell.feature.rankings

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import dev.risecircle.shell.feature.challenges.CompetitionActions
import dev.risecircle.shell.feature.challenges.TeamProposal
import dev.risecircle.shell.feature.today.TodayRepository
import java.time.LocalDate
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

enum class CompetitionFormat(val wire: String, val label: String) {
    INDIVIDUAL("individual", "Individual"),
    PAIR("pair", "Pairs"),
    TEAM("team", "Teams")
}

data class RankingsUiState(
    val circleId: String = "",
    val selectedFormat: CompetitionFormat = CompetitionFormat.INDIVIDUAL,
    val selectedWeek: String? = null,
    val rankings: RankingsResponseDto? = null,
    val previousRanks: Map<String, Int> = emptyMap(),
    val weeks: List<WeekSummaryDto> = emptyList(),
    val progression: ProgressionDto? = null,
    val dailyScore: DailyScoreDto? = null,
    val invites: List<TeamInviteDto> = emptyList(),
    val loading: Boolean = false,
    val conflictMessage: String? = null,
    val error: String? = null,
    val notice: String? = null
)

fun describeRankMovement(currentRank: Int, previousRank: Int?): String = when {
    previousRank == null -> "New entry"
    currentRank < previousRank -> "Up ${previousRank - currentRank}"
    currentRank > previousRank -> "Down ${currentRank - previousRank}"
    else -> "Unchanged"
}

@HiltViewModel
class RankingsViewModel @Inject constructor(
    private val repo: RankingsRepository,
    private val threads: AppDispatchers
) : ViewModel() {
    private val _ui = MutableStateFlow(RankingsUiState())
    val ui: StateFlow<RankingsUiState> = _ui.asStateFlow()

    private var refreshJob: Job? = null

    @Inject lateinit var today: TodayRepository
    @Inject internal lateinit var actions: CompetitionActions

    internal fun hide() {
        refreshJob?.cancel()
        _ui.value = _ui.value.blank()
    }

    fun loadBoard(circleId: String, scoreDate: String = "") = load(circleId, scoreDate)

    private fun load(circleId: String, date: String = "", selection: RankingsUiState = _ui.value,
        message: String? = null, write: (suspend () -> Outcome<*>)? = null) {
        val previous = _ui.value.rankings
        refreshJob?.cancel()
        val pending = selection.blank().copy(circleId = circleId, loading = true)
        _ui.value = pending
        refreshJob = viewModelScope.launch {
            val result = write?.invoke()
            if (result != null && result !is Outcome.Received) {
                _ui.value = pending.copy(loading = false, error = result.issue())
                return@launch
            }
            val format = pending.selectedFormat.wire
            val board = repo.getRankings(circleId, pending.selectedWeek, format)
            if (board !is Outcome.Received || board.value.circleId != circleId ||
                board.value.format != format || (pending.selectedWeek != null && board.value.weekStart != pending.selectedWeek)) {
                _ui.value = pending.copy(loading = false, notice = message,
                    error = if (board is Outcome.Received) "Board changed. Refresh to check again." else board.issue())
                return@launch
            }
            val weeks = repo.listWeeks(circleId)
            val progress = repo.getProgression()
            val invites = repo.listTeamInvites()
            val day = if (date.isBlank()) today.getToday() else null
            val local = date.ifBlank { (day as? Outcome.Received)?.value?.localDate.orEmpty() }
            val daily = if (local.isNotBlank() && pending.selectedWeek == null) repo.getDailyScore(local, circleId) else null
            val results = listOfNotNull(weeks, progress, invites, day, daily)
            val lost = results.filterIsInstance<Outcome.Denied>().firstOrNull { it.status == 401 || it.status == 403 }
            if (lost != null) {
                _ui.value = pending.copy(loading = false, error = lost.issue())
                return@launch
            }
            _ui.value = pending.copy(
                loading = false, rankings = board.value, previousRanks = board.value.comparableRanks(previous),
                weeks = (weeks as? Outcome.Received)?.value?.weeks.orEmpty(),
                progression = (progress as? Outcome.Received)?.value,
                dailyScore = (daily as? Outcome.Received)?.value?.takeIf { it.circleId == circleId && it.date == local },
                invites = (invites as? Outcome.Received)?.value?.invites.orEmpty().filter {
                    it.circleId == circleId && it.status == "pending"
                },
                notice = message ?: "Some details are unavailable. Refresh to check again.".takeIf {
                    results.any { it !is Outcome.Received }
                })
        }
    }

    fun selectFormat(format: CompetitionFormat) {
        val state = _ui.value
        if (!state.loading) load(state.circleId, selection = state.copy(selectedFormat = format))
    }

    fun selectWeek(weekStart: String) {
        val state = _ui.value
        if (!state.loading) load(state.circleId, selection = state.copy(selectedWeek = weekStart.ifBlank { null }))
    }

    fun decideInvite(inviteId: String, decision: String) {
        val state = _ui.value
        if (!state.loading && state.invites.any { it.inviteId == inviteId })
            load(state.circleId, message = "Invitation updated.") { repo.decideTeamInvite(inviteId, decision) }
    }

    internal fun propose(proposal: TeamProposal) {
        val state = _ui.value
        if (!state.loading && state.rankings != null)
            load(state.circleId, message = "Invitations sent.") { actions.team(state.circleId, proposal) }
    }
}

internal fun RankingsUiState.blank() = RankingsUiState(circleId, selectedFormat, selectedWeek)

internal fun RankingsResponseDto.comparableRanks(previous: RankingsResponseDto?): Map<String, Int> {
    if (previous == null || circleId != previous.circleId || weekStart != previous.weekStart ||
        format != previous.format || revision < previous.revision) return emptyMap()
    return if (format == "individual") previous.entries.associate { it.principalId to it.rank }
        else previous.teamEntries.associate { it.rosterId to it.rank }
}

internal fun nextMonday(day: String): String? = runCatching {
    val date = LocalDate.parse(day)
    date.plusDays(8L - date.dayOfWeek.value).toString()
}.getOrNull()
