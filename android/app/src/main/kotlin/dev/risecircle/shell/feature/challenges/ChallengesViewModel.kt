package dev.risecircle.shell.feature.challenges

import android.os.SystemClock
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.issue
import dev.risecircle.shell.feature.circles.CirclesRepository
import dev.risecircle.shell.feature.goals.GoalsRepository
import java.time.Duration
import java.time.Instant
import javax.inject.Inject
import kotlinx.coroutines.Job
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

internal fun AttemptViewDto.acceptsUnit(unit: String?): Boolean =
    mode == "log_rule" && !requiredUnit.isNullOrBlank() && requiredUnit == unit &&
        (targetAmount ?: 0) in 1..10000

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
    val serverNowEpochMs: Long = 0L,
    val error: String? = null,
    val statusBanner: String? = null,
    val people: Map<String, String> = emptyMap(),
    val goals: Map<String, String> = emptyMap(),
    val goalIssue: String? = null,
    val goalUnits: Map<String, String> = emptyMap(),
    val sampledAt: Long? = null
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
    savedState: SavedStateHandle
) : ViewModel() {

    // On a real circle route keep the form in the scoped VM, out of navigation saved state.
    private val circle = savedState.get<String>("circleId")
    private val draft = if (circle == null) savedState else SavedStateHandle()
    @Inject lateinit var circles: CirclesRepository
    @Inject lateinit var goals: GoalsRepository
    @Inject internal lateinit var actions: CompetitionActions
    private var task: Job? = null
    private var archive = false
    private var viewer: String? = null
    private var anchor = 0L

    private val _ui = MutableStateFlow(
        ChallengesUiState(
            draftConditions = draft.get<String>(KEY_CONDITIONS) ?: "",
            draftStakes = draft.get<String>(KEY_STAKES) ?: "",
            draftHoursAhead = draft.get<Int>(KEY_HOURS) ?: 24,
            draftMode = draft.get<String>(KEY_MODE) ?: "manual_proof",
            selectedParticipantIds = draft.get<List<String>>(KEY_PARTICIPANTS)?.toSet() ?: emptySet()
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
            draft[KEY_CONDITIONS] = nextCond
            draft[KEY_STAKES] = nextStakes
            draft[KEY_HOURS] = nextHours
            draft[KEY_MODE] = nextMode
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
            draft[KEY_PARTICIPANTS] = next.toList()
            cur.copy(selectedParticipantIds = next, error = null)
        }
    }

    fun selectGoal(goalId: String?) {
        draft[KEY_GOAL_ID] = goalId
        _ui.update { it.copy(selectedGoalId = goalId, error = null) }
    }

    fun remainingSeconds(deadlineIso: String, serverNowMs: Long = _ui.value.serverNowEpochMs): Long {
        return runCatching {
            val dl = Instant.parse(deadlineIso)
            val now = Instant.ofEpochMilli(serverNowMs)
            (Duration.between(now, dl).toMillis().coerceAtLeast(0L) + 999L) / 1000L
        }.getOrDefault(0L)
    }

    fun onServerClockTick(serverNowMs: Long, watchedDeadlines: List<String> = emptyList()) {
        val hitZero = watchedDeadlines.any { remainingSeconds(it, serverNowMs) == 0L }
        _ui.update { it.copy(serverNowEpochMs = serverNowMs) }
        if (hitZero) {
            refreshChallenges()
        }
    }

    internal fun enter(actor: String, history: Boolean = false) {
        viewer = actor
        archive = history
        refreshChallenges()
    }

    internal fun hide() {
        task?.cancel()
        _ui.update { it.copy(challenges = emptyList(), people = emptyMap(), goals = emptyMap(), goalUnits = emptyMap(),
            selectedGoalId = null, sampledAt = null, loading = false, statusBanner = null) }
    }

    internal fun tick() {
        val before = _ui.value
        val sampled = before.sampledAt ?: return
        if (before.loading) return
        val next = anchor + (SystemClock.elapsedRealtime() - sampled)
        val crossing = (before.pendingAttempts + before.activeAttempts).filter {
            it.state in setOf("invited", "accepted") && remainingSeconds(it.deadline) > 0 &&
                remainingSeconds(it.deadline, next) == 0L
        }
        onServerClockTick(next, crossing.map { it.deadline })
    }

    fun refreshChallenges() {
        task?.cancel()
        _ui.update { it.copy(loading = true, error = null, goalIssue = null, selectedGoalId = null,
            challenges = emptyList(), people = emptyMap(), goals = emptyMap(), goalUnits = emptyMap(), sampledAt = null) }
        task = viewModelScope.launch {
            val res = if (archive) actions.archive() else repo.listMyChallenges()
            if (res !is Outcome.Received) {
                _ui.update { it.copy(loading = false, error = res.issue(), selectedParticipantIds = emptySet()) }
                return@launch
            }
            val actor = viewer
            val rows = res.value.challenges.mapNotNull { challenge ->
                if (circle != null && challenge.circleId != circle) return@mapNotNull null
                val mine = challenge.attempts.filter {
                    it.circleId == challenge.circleId && it.challengeId == challenge.challengeId &&
                        it.reviewerId == challenge.creatorId &&
                        (actor == null || it.otherParty(actor) != null)
                }
                if (mine.isEmpty()) null else challenge.copy(attempts = mine)
            }
            val names = mutableMapOf<String, String>()
            var sample: Long? = null
            var units = emptyMap<String, String>()
            var goalMap = emptyMap<String, String>()
            var warning: String? = null
            if (circle != null) {
                val roster = circles.listMembers(circle)
                val time = (roster as? Outcome.Received)?.value?.serverTime?.let {
                    runCatching { Instant.parse(it).toEpochMilli() }.getOrNull()
                }
                if (roster !is Outcome.Received || time == null || roster.value.items.none { it.principalId == actor }) {
                    _ui.value = ChallengesUiState(error = if (roster is Outcome.Received)
                        "Couldn’t verify circle membership or time." else roster.issue())
                    return@launch
                }
                anchor = time
                sample = SystemClock.elapsedRealtime()
                roster.value.items.forEach { names[it.principalId] = it.displayName }
                if (rows.any { c -> c.attempts.any { it.participantId == actor && it.mode == "log_rule" && it.state == "invited" } }) {
                    when (val result = goals.listGoals()) {
                        is Outcome.Received -> {
                            units = result.value.items.associate { it.id to it.unit }
                            goalMap = result.value.items.associate { it.id to "${it.title} · ${it.unit}" }
                        }
                        else -> warning = result.issue()
                    }
                }
            } else if (archive) {
                for (id in rows.map { it.circleId }.distinct()) {
                    val members = circles.listMembers(id)
                    if (members is Outcome.Received) members.value.items.forEach {
                        names["$id/${it.principalId}"] = it.displayName
                    }
                }
            }
            _ui.update { it.copy(loading = false, challenges = rows, people = names,
                goals = goalMap, goalUnits = units, goalIssue = warning, sampledAt = sample,
                serverNowEpochMs = if (sample != null) anchor + (SystemClock.elapsedRealtime() - sample)
                    else it.serverNowEpochMs,
                selectedParticipantIds = it.selectedParticipantIds.intersect(names.keys) - actor.orEmpty()) }
        }
    }

    fun createChallenge(circleId: String) {
        val snap = _ui.value
        val cond = snap.draftConditions.trim()
        if (snap.loading || circle != null && (circleId != circle || snap.sampledAt == null)) return
        if (cond.isEmpty() || snap.selectedParticipantIds.size !in 1..20 ||
            !snap.people.keys.containsAll(snap.selectedParticipantIds)) {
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
        task = viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null, statusBanner = null) }
            when (val res = repo.createChallenge(circleId, req)) {
                is Outcome.Received -> {
                    draft[KEY_CONDITIONS] = ""
                    draft[KEY_STAKES] = ""
                    draft[KEY_PARTICIPANTS] = emptyList<String>()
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
                else -> failedWrite(res)
            }
        }
    }

    fun decideAttempt(attemptId: String, choice: String, deadlineIso: String) {
        if (remainingSeconds(deadlineIso) == 0L) {
            refreshChallenges()
            _ui.update { it.copy(error = "Deadline reached. Reloaded authoritative status.") }
            return
        }
        val state = _ui.value
        val attempt = state.pendingAttempts.singleOrNull { it.attemptId == attemptId } ?: return
        if (state.loading || attempt.participantId != viewer || attempt.deadline != deadlineIso) return
        val goalId = if (choice == "accept" && attempt.mode == "log_rule") {
            state.selectedGoalId?.takeIf { it in state.goals && attempt.acceptsUnit(state.goalUnits[it]) } ?: return
        } else null
        task = viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null, statusBanner = null) }
            when (val res = repo.decideAttempt(attemptId, choice, goalId)) {
                is Outcome.Received -> refreshChallenges()
                else -> failedWrite(res)
            }
        }
    }

    private fun failedWrite(result: Outcome<*>) {
        _ui.update { it.copy(loading = false, challenges = emptyList(), people = emptyMap(),
            goals = emptyMap(), goalUnits = emptyMap(), sampledAt = null, error = result.issue(), selectedGoalId = null) }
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

internal fun AttemptViewDto.otherParty(actor: String): String? = when {
    participantId == reviewerId -> null
    actor == participantId -> reviewerId
    actor == reviewerId -> participantId
    else -> null
}
