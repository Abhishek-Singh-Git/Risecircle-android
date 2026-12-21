package dev.risecircle.shell.feature.today

import android.content.Context
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class TodayRepository @Inject constructor(
    @ApplicationContext private val context: Context,
    private val api: TodayApi,
    private val sessions: SessionManager,
    private val pendingStore: PendingLogStore
) {
    suspend fun getToday(): Outcome<TodayResponseDto> =
        sessions.withAuthenticatedCall { token -> api.getToday("Bearer $token") }

    suspend fun getFeed(date: String? = null): Outcome<FeedResponseDto> =
        sessions.withAuthenticatedCall { token -> api.getFeed("Bearer $token", date) }

    suspend fun pendingLogs(): List<PendingLogEntry> {
        val auth = sessions.state.value as? SessionState.Authenticated ?: return emptyList()
        return pendingStore.listForSession(auth.sessionId)
    }

    suspend fun logActivity(goalId: String, localDate: String, amount: Int): Outcome<ActivityLogViewDto> {
        val auth = sessions.state.value as? SessionState.Authenticated ?: return Outcome.Unknown
        val clientUuid = UUID.randomUUID().toString()
        val entry = PendingLogEntry(
            clientUuid = clientUuid,
            sessionId = auth.sessionId,
            goalId = goalId,
            localDate = localDate,
            amount = amount,
            createdAtMs = System.currentTimeMillis()
        )
        pendingStore.enqueue(entry)
        val outcome = sessions.sendLog(api, entry)
        when (outcome) {
            is Outcome.Received -> pendingStore.remove(clientUuid)
            is Outcome.Denied -> {
                if (outcome.status == 409) {
                    pendingStore.markStaleConflict(clientUuid)
                } else {
                    pendingStore.remove(clientUuid)
                }
            }
            is Outcome.Unavailable, Outcome.Unknown -> PendingLogSyncWorker.enqueueDrain(context)
        }
        return outcome
    }

    suspend fun discardPending(clientUuid: String) = pendingStore.remove(clientUuid)

    suspend fun patchLog(logId: String, amount: Int, version: Long): Outcome<ActivityLogViewDto> =
        sessions.withAuthenticatedCall { token ->
            api.patchLog("Bearer $token", logId, ActivityLogPatchRequestDto(amount = amount, version = version))
        }

    suspend fun deleteLog(logId: String): Outcome<Unit> =
        sessions.withAuthenticatedCall { token -> api.deleteLog("Bearer $token", logId) }
}

internal suspend fun SessionManager.sendLog(api: TodayApi, entry: PendingLogEntry) =
    withAuthenticatedCall { token ->
        api.createLog(
            "Bearer $token",
            entry.goalId,
            ActivityLogCreateRequestDto(
                clientUuid = entry.clientUuid,
                amount = entry.amount,
                date = entry.localDate
            )
        )
    }
