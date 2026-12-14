package dev.risecircle.shell.feature.today

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import androidx.hilt.work.HiltWorker
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

private val Context.pendingLogsStore: DataStore<Preferences> by preferencesDataStore(
    name = "pending_activity_logs"
)

@Serializable
data class PendingLogEntry(
    val clientUuid: String,
    val sessionId: String,
    val goalId: String,
    val localDate: String,
    val amount: Int,
    val createdAtMs: Long,
    val staleDateConflict: Boolean = false
)

@Singleton
class PendingLogStore @Inject constructor(
    @ApplicationContext private val context: Context,
    private val dispatchers: AppDispatchers
) {
    private val keyEntries = stringPreferencesKey("entries_json")
    private val json = Json { ignoreUnknownKeys = true }

    suspend fun listForSession(sessionId: String): List<PendingLogEntry> = withContext(dispatchers.io) {
        val raw = context.pendingLogsStore.data.first()[keyEntries] ?: return@withContext emptyList()
        runCatching { json.decodeFromString<List<PendingLogEntry>>(raw) }
            .getOrDefault(emptyList())
            .filter { it.sessionId == sessionId }
            .sortedBy { it.createdAtMs }
    }

    suspend fun enqueue(entry: PendingLogEntry) = withContext(dispatchers.io) {
        context.pendingLogsStore.edit { prefs ->
            val current = prefs[keyEntries]?.let {
                runCatching { json.decodeFromString<List<PendingLogEntry>>(it) }.getOrNull()
            }.orEmpty()
            val updated = current.filterNot { it.clientUuid == entry.clientUuid } + entry
            prefs[keyEntries] = json.encodeToString(updated)
        }
    }

    suspend fun markStaleConflict(clientUuid: String) = withContext(dispatchers.io) {
        context.pendingLogsStore.edit { prefs ->
            val current = prefs[keyEntries]?.let {
                runCatching { json.decodeFromString<List<PendingLogEntry>>(it) }.getOrNull()
            }.orEmpty()
            val updated = current.map {
                if (it.clientUuid == clientUuid) it.copy(staleDateConflict = true) else it
            }
            prefs[keyEntries] = json.encodeToString(updated)
        }
    }

    suspend fun remove(clientUuid: String) = withContext(dispatchers.io) {
        context.pendingLogsStore.edit { prefs ->
            val current = prefs[keyEntries]?.let {
                runCatching { json.decodeFromString<List<PendingLogEntry>>(it) }.getOrNull()
            }.orEmpty()
            prefs[keyEntries] = json.encodeToString(current.filterNot { it.clientUuid == clientUuid })
        }
    }

    suspend fun purgeAll() = withContext(dispatchers.io) {
        context.pendingLogsStore.edit { it.clear() }
    }
}

@HiltWorker
class PendingLogSyncWorker @AssistedInject constructor(
    @Assisted appContext: Context,
    @Assisted params: WorkerParameters,
    private val store: PendingLogStore,
    private val api: TodayApi,
    private val sessions: SessionManager
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val auth = sessions.state.value as? SessionState.Authenticated
        if (auth == null) {
            store.purgeAll()
            return Result.success()
        }
        val entries = store.listForSession(auth.sessionId).filterNot { it.staleDateConflict }
        for (entry in entries) {
            val outcome = sessions.withAuthenticatedCall { bearer ->
                api.createLog(
                    bearer,
                    entry.goalId,
                    ActivityLogCreateRequestDto(
                        clientUuid = entry.clientUuid,
                        amount = entry.amount,
                        date = entry.localDate
                    )
                )
            }
            when (outcome) {
                is Outcome.Received -> store.remove(entry.clientUuid)
                is Outcome.Denied -> {
                    if (outcome.status == 409) {
                        store.markStaleConflict(entry.clientUuid)
                    } else {
                        store.remove(entry.clientUuid)
                    }
                }
                is Outcome.Unavailable -> return Result.retry()
                Outcome.Unknown -> return Result.retry()
            }
        }
        return Result.success()
    }

    companion object {
        fun enqueueDrain(context: Context) {
            val req = OneTimeWorkRequestBuilder<PendingLogSyncWorker>()
                .setConstraints(
                    Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
                )
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "pending_activity_logs_drain",
                ExistingWorkPolicy.KEEP,
                req
            )
        }
    }
}
