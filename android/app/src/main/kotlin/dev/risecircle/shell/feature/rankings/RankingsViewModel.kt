package dev.risecircle.shell.feature.rankings

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import java.time.LocalDate
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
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
    val error: String? = null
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

    fun loadBoard(circleId: String, scoreDate: String = LocalDate.now().toString()) {
        _ui.update { it.copy(circleId = circleId, loading = true, error = null, conflictMessage = null) }
        refreshJob?.cancel()
        refreshJob = viewModelScope.launch(threads.io) {
            val state = _ui.value
            val prevMap = state.rankings?.let { prev ->
                when (prev.format) {
                    "individual" -> prev.entries.associate { it.principalId to it.rank }
                    else -> prev.teamEntries.associate { it.rosterId to it.rank }
                }
            } ?: emptyMap()

            val boardOutcome = repo.getRankings(circleId, state.selectedWeek, state.selectedFormat.wire)
            val weeksOutcome = repo.listWeeks(circleId)
            val progOutcome = repo.getProgression()
            val dailyOutcome = repo.getDailyScore(scoreDate, circleId)
            val invitesOutcome = repo.listTeamInvites()

            _ui.update { cur ->
                val board = (boardOutcome as? Outcome.Received)?.value
                val weeks = (weeksOutcome as? Outcome.Received)?.value?.weeks ?: cur.weeks
                val prog = (progOutcome as? Outcome.Received)?.value ?: cur.progression
                val daily = (dailyOutcome as? Outcome.Received)?.value ?: cur.dailyScore
                val invites = (invitesOutcome as? Outcome.Received)?.value?.invites ?: cur.invites

                val err = when (boardOutcome) {
                    is Outcome.Denied -> boardOutcome.problem.name.lowercase().replace('_', ' ')
                    is Outcome.Unavailable -> "Offline or server unavailable — showing last synced board"
                    Outcome.Unknown -> "Unable to load rankings"
                    is Outcome.Received -> null
                }
                val conflict = if (boardOutcome is Outcome.Denied && boardOutcome.status == 409) {
                    "Board revision changed while refreshing. Tap Refresh to sync."
                } else {
                    null
                }
                cur.copy(
                    rankings = board ?: cur.rankings,
                    previousRanks = if (board != null) prevMap else cur.previousRanks,
                    weeks = weeks,
                    progression = prog,
                    dailyScore = daily,
                    invites = invites,
                    loading = false,
                    conflictMessage = conflict,
                    error = err
                )
            }
        }
    }

    fun selectFormat(format: CompetitionFormat) {
        val cid = _ui.value.circleId
        _ui.update { it.copy(selectedFormat = format) }
        if (cid.isNotBlank()) loadBoard(cid)
    }

    fun selectWeek(weekStart: String) {
        val cid = _ui.value.circleId
        _ui.update { it.copy(selectedWeek = weekStart) }
        if (cid.isNotBlank()) loadBoard(cid)
    }

    fun decideInvite(inviteId: String, decision: String) {
        val cid = _ui.value.circleId
        viewModelScope.launch(threads.io) {
            when (val out = repo.decideTeamInvite(inviteId, decision)) {
                is Outcome.Received -> if (cid.isNotBlank()) loadBoard(cid)
                is Outcome.Denied -> {
                    val msg = if (out.status == 409) {
                        "Roster is already locked or you are enrolled in another roster this week."
                    } else {
                        out.problem.name.lowercase().replace('_', ' ')
                    }
                    _ui.update { it.copy(conflictMessage = msg) }
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(error = "Offline — cannot submit invite decision.")
                }
                Outcome.Unknown -> _ui.update {
                    it.copy(error = "Unexpected error updating invite.")
                }
            }
        }
    }
}
