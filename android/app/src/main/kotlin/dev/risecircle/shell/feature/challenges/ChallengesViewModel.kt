package dev.risecircle.shell.feature.challenges

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import java.time.Duration
import java.time.Instant
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

enum class AttemptBucket { PENDING, ACTIVE, RESOLVED }

fun AttemptViewDto.bucket(): AttemptBucket = when (state) {
    "invited" -> AttemptBucket.PENDING
    "accepted", "submitted", "waiting_review" -> AttemptBucket.ACTIVE
    else -> AttemptBucket.RESOLVED
}

data class ChallengesUiState(
    val loading: Boolean = false,
    val challenges: List<ChallengeViewDto> = emptyList(),
    val draftConditions: String = "",
    val draftStakes: String = "",
    val draftHoursAhead: Int = 24,
    val draftMode: String = "manual_proof",
    val draftLogUnit: String = "minutes",
    val draftLogTarget: Int = 30,
    val selectedParticipantIds: Set<String> = emptySet(),
    val selectedGoalId: String? = null,
    val showUnfinishedModes: Boolean = false,
    val serverNowEpochMs: Long = System.currentTimeMillis(),
    val error: String? = null,
    val statusBanner: String? = null
) {
    val pendingAttempts: List<AttemptViewDto>
        get() = challenges.flatMap { it.attempts }.filter { it.bucket() == AttemptBucket.PENDING }

    val activeAttempts: List<AttemptViewDto>
        get() = challenges.flatMap { it.attempts }.filter { it.bucket() == AttemptBucket.ACTIVE }

    val resolvedAttempts: List<AttemptViewDto>
        get() = challenges.flatMap { it.attempts }.filter { it.bucket() == AttemptBucket.RESOLVED }
}

@HiltViewModel
class ChallengesViewModel @Inject constructor(
    private val repo: ChallengesRepository,
    private val savedState: SavedStateHandle
) : ViewModel() {

    private val _ui = MutableStateFlow(
        ChallengesUiState(
            draftConditions = savedState.get<String>(KEY_CONDITIONS) ?: "",
            draftStakes = savedState.get<String>(KEY_STAKES) ?: "",
            draftHoursAhead = savedState.get<Int>(KEY_HOURS) ?: 24,
            draftMode = savedState.get<String>(KEY_MODE) ?: "manual_proof",
            selectedParticipantIds = savedState.get<List<String>>(KEY_PARTICIPANTS)?.toSet() ?: emptySet(),
            selectedGoalId = savedState.get<String>(KEY_GOAL_ID)
        )
    )
    val ui: StateFlow<ChallengesUiState> = _ui.asStateFlow()

    fun updateDraft(
        conditions: String? = null,
        stakes: String? = null,
        hoursAhead: Int? = null,
        mode: String? = null,
        logUnit: String? = null,
        logTarget: Int? = null
    ) {
        _ui.update { cur ->
            val nextCond = conditions ?: cur.draftConditions
            val nextStakes = stakes ?: cur.draftStakes
            val nextHours = (hoursAhead ?: cur.draftHoursAhead).coerceIn(1, 720)
            val nextMode = mode ?: cur.draftMode
            savedState[KEY_CONDITIONS] = nextCond
            savedState[KEY_STAKES] = nextStakes
            savedState[KEY_HOURS] = nextHours
            savedState[KEY_MODE] = nextMode
            cur.copy(
                draftConditions = nextCond,
                draftStakes = nextStakes,
                draftHoursAhead = nextHours,
                draftMode = nextMode,
                draftLogUnit = logUnit ?: cur.draftLogUnit,
                draftLogTarget = (logTarget ?: cur.draftLogTarget).coerceIn(1, 10000),
                error = null
            )
        }
    }

    fun toggleParticipant(userId: String) {
        _ui.update { cur ->
            val next = if (userId in cur.selectedParticipantIds) {
                cur.selectedParticipantIds - userId
            } else {
                cur.selectedParticipantIds + userId
            }
            savedState[KEY_PARTICIPANTS] = next.toList()
            cur.copy(selectedParticipantIds = next, error = null)
        }
    }

    fun selectGoal(goalId: String?) {
        savedState[KEY_GOAL_ID] = goalId
        _ui.update { it.copy(selectedGoalId = goalId, error = null) }
    }

    fun remainingSeconds(deadlineIso: String, serverNowMs: Long = _ui.value.serverNowEpochMs): Long {
        return runCatching {
            val dl = Instant.parse(deadlineIso)
            val now = Instant.ofEpochMilli(serverNowMs)
            Duration.between(now, dl).seconds.coerceAtLeast(0L)
        }.getOrDefault(0L)
    }

    fun onServerClockTick(serverNowMs: Long, watchedDeadlines: List<String> = emptyList()) {
        val hitZero = watchedDeadlines.any { remainingSeconds(it, serverNowMs) == 0L }
        _ui.update { it.copy(serverNowEpochMs = serverNowMs) }
        if (hitZero) {
            refreshChallenges()
        }
    }

    fun refreshChallenges() {
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val res = repo.listMyChallenges()) {
                is Outcome.Ok -> _ui.update {
                    it.copy(
                        loading = false,
                        challenges = res.value.challenges,
                        serverNowEpochMs = System.currentTimeMillis()
                    )
                }
                else -> _ui.update {
                    it.copy(loading = false, error = outcomeMessage(res))
                }
            }
        }
    }

    fun createChallenge(circleId: String) {
        val snap = _ui.value
        val cond = snap.draftConditions.trim()
        if (cond.isEmpty() || snap.selectedParticipantIds.isEmpty()) {
            _ui.update { it.copy(error = "Enter conditions and select at least one participant.") }
            return
        }
        val deadline = Instant.ofEpochMilli(snap.serverNowEpochMs)
            .plusSeconds(snap.draftHoursAhead * 3600L)
            .toString()
        val req = ChallengeCreateRequestDto(
            conditions = cond,
            stakes = snap.draftStakes.trim().ifEmpty { null },
            deadline = deadline,
            participantIds = snap.selectedParticipantIds.toList(),
            mode = snap.draftMode,
            logRule = if (snap.draftMode == "log_rule") {
                LogRuleSpecDto(snap.draftLogUnit, snap.draftLogTarget)
            } else {
                null
            }
        )
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val res = repo.createChallenge(circleId, req)) {
                is Outcome.Ok -> {
                    savedState[KEY_CONDITIONS] = ""
                    savedState[KEY_STAKES] = ""
                    savedState[KEY_PARTICIPANTS] = emptyList<String>()
                    _ui.update {
                        it.copy(
                            loading = false,
                            challenges = listOf(res.value) + it.challenges,
                            draftConditions = "",
                            draftStakes = "",
                            selectedParticipantIds = emptySet(),
                            statusBanner = "Challenge created"
                        )
                    }
                }
                else -> _ui.update { it.copy(loading = false, error = outcomeMessage(res)) }
            }
        }
    }

    fun decideAttempt(attemptId: String, choice: String, deadlineIso: String) {
        if (remainingSeconds(deadlineIso) == 0L) {
            refreshChallenges()
            _ui.update { it.copy(error = "Deadline reached. Reloaded authoritative status.") }
            return
        }
        val goalId = if (choice == "accept") _ui.value.selectedGoalId else null
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            when (val res = repo.decideAttempt(attemptId, choice, goalId)) {
                is Outcome.Ok -> refreshChallenges()
                else -> _ui.update { it.copy(loading = false, error = outcomeMessage(res)) }
            }
        }
    }

    private fun outcomeMessage(outcome: Outcome<*>): String = when (outcome) {
        is Outcome.Offline -> "Offline — reconnect to update challenges."
        is Outcome.Rejected -> outcome.problem.detail ?: outcome.problem.title ?: "Request rejected (${outcome.code})."
        is Outcome.Denied -> "Access denied or session expired."
        is Outcome.Unavailable -> "Service temporarily unavailable."
        is Outcome.Unknown -> "Unexpected network error."
        is Outcome.Ok -> ""
    }

    companion object {
        private const val KEY_CONDITIONS = "challenge_draft_conditions"
        private const val KEY_STAKES = "challenge_draft_stakes"
        private const val KEY_HOURS = "challenge_draft_hours"
        private const val KEY_MODE = "challenge_draft_mode"
        private const val KEY_PARTICIPANTS = "challenge_draft_participants"
        private const val KEY_GOAL_ID = "challenge_selected_goal_id"
    }
}
