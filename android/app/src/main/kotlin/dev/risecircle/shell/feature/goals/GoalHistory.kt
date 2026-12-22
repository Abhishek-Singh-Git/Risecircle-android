package dev.risecircle.shell.feature.goals

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.appOrigin
import dev.risecircle.shell.core.network.originRetrofit
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.issue
import dev.risecircle.shell.feature.recovery.RecoveryStore
import dev.risecircle.shell.feature.today.TodayRepository
import java.time.LocalDate
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import retrofit2.Response
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.Path

@Serializable
internal data class GoalDay(
    @SerialName("local_date") val localDate: String,
    val amount: Int, val target: Int, val closed: Boolean, val kept: Boolean
)

@Serializable
internal data class GoalHistory(
    @SerialName("goal_id") val goalId: String,
    @SerialName("current_streak") val streak: Int,
    @SerialName("projection_version") val version: Long,
    val items: List<GoalDay>,
    @SerialName("next_cursor") val nextCursor: String? = null
)

internal interface HistoryApi {
    @GET("/v1/goals/{goal_id}/history")
    suspend fun history(@Header("Authorization") auth: String, @Path("goal_id") id: String): Response<GoalHistory>
}

internal fun GoalHistory.missedYesterday(today: String): Boolean {
    val yesterday = runCatching { LocalDate.parse(today).minusDays(1).toString() }.getOrNull() ?: return false
    return items.any { it.localDate == yesterday && it.closed && !it.kept }
}

internal data class HistoryState(
    val history: GoalHistory? = null, val offer: Boolean = false, val error: String? = null
)

@HiltViewModel
internal class HistoryViewModel @Inject constructor(
    private val sessions: SessionManager,
    private val today: TodayRepository,
    private val recovery: RecoveryStore
) : ViewModel() {
    private val api by lazy { originRetrofit(appOrigin, transfer = false).create(HistoryApi::class.java) }
    private val current = MutableStateFlow(HistoryState())
    val state = current.asStateFlow()
    private var job: Job? = null

    fun dismiss() { current.value = current.value.copy(offer = false) }

    fun hide() {
        job?.cancel()
        current.value = HistoryState()
    }

    fun load(id: String) {
        hide()
        val auth = sessions.state.value as? SessionState.Authenticated ?: return
        job = viewModelScope.launch {
            val day = today.getToday()
            if (day !is Outcome.Received) {
                current.value = HistoryState(error = day.issue())
                return@launch
            }
            val result = sessions.withAuthenticatedCall { token -> api.history("Bearer $token", id) }
            if (sessions.state.value != auth) return@launch
            if (result !is Outcome.Received) {
                current.value = HistoryState(error = result.issue())
                return@launch
            }
            val history = result.value
            if (history.goalId != id) {
                current.value = HistoryState(error = "Couldn’t verify this goal.")
                return@launch
            }
            val offer = try {
                history.missedYesterday(day.value.localDate) &&
                    recovery.claimClosedDayPrompt(auth.sessionId, day.value.localDate)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                false
            }
            current.value = HistoryState(history, offer)
        }
    }
}
