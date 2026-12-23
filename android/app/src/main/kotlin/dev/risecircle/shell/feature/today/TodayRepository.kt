package dev.risecircle.shell.feature.today

import android.content.Context
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.io.IOException
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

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

    internal fun pendingChanges() = pendingStore.changes()

    suspend fun pendingLogs(): List<PendingLogEntry> {
        val auth = sessions.state.value as? SessionState.Authenticated ?: return emptyList()
        return pendingStore.ownedBy(auth)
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
            createdAtMs = System.currentTimeMillis(),
            ownerId = auth.profile.id
        )
        try {
            pendingStore.enqueue(entry)
            return submit(entry)
        } finally {
            // Navigation may cancel the foreground HTTP request after the durable write.
            if (!currentCoroutineContext().isActive) withContext(NonCancellable + pendingStore.io) {
                PendingLogSyncWorker.enqueueDrain(context)
            }
        }
    }

    private suspend fun submit(entry: PendingLogEntry): Outcome<ActivityLogViewDto> {
        val outcome = sessions.sendLog(api, entry)
        pendingStore.settle(entry, outcome)
        if (logDisposition(entry, outcome) == LogDisposition.RETRY) {
            withContext(pendingStore.io) { PendingLogSyncWorker.enqueueDrain(context) }
            return if (outcome is Outcome.Received) Outcome.Unknown else outcome
        }
        return outcome
    }

    internal suspend fun retry(id: String): Outcome<ActivityLogViewDto> {
        val entry = pendingLogs().firstOrNull { it.clientUuid == id } ?: return Outcome.Unknown
        return submit(entry)
    }

    suspend fun discardPending(clientUuid: String) {
        if (pendingLogs().any { it.clientUuid == clientUuid }) pendingStore.remove(clientUuid)
    }

    suspend fun patchLog(logId: String, amount: Int, version: Long): Outcome<ActivityLogViewDto> =
        sessions.withAuthenticatedCall { token ->
            api.patchLog("Bearer $token", logId, ActivityLogPatchRequestDto(amount = amount, version = version))
        }

    suspend fun deleteLog(logId: String): Outcome<Unit> =
        sessions.withAuthenticatedCall { token -> api.deleteLog("Bearer $token", logId) }
}

internal suspend fun SessionManager.sendLog(api: TodayApi, entry: PendingLogEntry) =
    withAuthenticatedCall { token ->
        val active = state.value as? SessionState.Authenticated
        if (active == null || !entry.belongsTo(active)) throw IOException("Session changed")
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
