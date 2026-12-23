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
import dagger.Module
import dagger.Provides
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.session.SignOutCleanup
import dev.risecircle.shell.core.storage.PrivateRecords
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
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
    val staleDateConflict: Boolean = false,
    val ownerId: String? = null,
    val deniedStatus: Int? = null
)

@Singleton
class PendingLogStore @Inject constructor(
    @ApplicationContext private val context: Context,
    private val dispatchers: AppDispatchers
) {
    internal val io get() = dispatchers.io
    private val keyEntries = stringPreferencesKey("entries_json")
    private val json = Json { ignoreUnknownKeys = true }

    private fun decode(raw: String): List<PendingLogEntry> =
        json.decodeFromString(if (raw.startsWith("[")) raw else PrivateRecords.read("activity", raw))

    private suspend fun changeRows(transform: (List<PendingLogEntry>) -> List<PendingLogEntry>) =
        withContext(dispatchers.io) {
            context.pendingLogsStore.edit { prefs ->
                val rows = transform(prefs[keyEntries]?.let(::decode).orEmpty())
                if (rows.isEmpty()) prefs.remove(keyEntries)
                else prefs[keyEntries] = PrivateRecords.seal("activity", json.encodeToString(rows))
            }
        }

    private suspend fun rows(): List<PendingLogEntry> = withContext(dispatchers.io) {
        val raw = context.pendingLogsStore.data.first()[keyEntries] ?: return@withContext emptyList()
        // One-time upgrade of the previous JSON queue without inventing an owner for older entries.
        if (raw.startsWith("[")) changeRows { it }
        decode(raw).sortedBy { it.createdAtMs }
    }

    // Signal each committed queue change, including the first snapshot after resume.
    // Keep encrypted records and other accounts' contents outside the UI layer.
    internal fun changes() = context.pendingLogsStore.data.map { Unit }.flowOn(io)

    suspend fun listForSession(sessionId: String): List<PendingLogEntry> =
        rows().filter { it.sessionId == sessionId }

    internal suspend fun ownedBy(auth: SessionState.Authenticated) = rows().filter { it.belongsTo(auth) }

    suspend fun enqueue(entry: PendingLogEntry) = changeRows { rows ->
        rows.filterNot { it.clientUuid == entry.clientUuid } + entry
    }

    suspend fun markStaleConflict(clientUuid: String) = markDenied(clientUuid, 409)

    private suspend fun markDenied(id: String, status: Int) = changeRows { rows ->
        rows.map { if (it.clientUuid == id) it.copy(staleDateConflict = status == 409, deniedStatus = status) else it }
    }

    suspend fun remove(clientUuid: String) = changeRows { rows -> rows.filterNot { it.clientUuid == clientUuid } }

    internal suspend fun purgeOwner(auth: SessionState.Authenticated) =
        changeRows { rows -> rows.filterNot { it.belongsTo(auth) } }

    suspend fun purgeAll() = withContext(dispatchers.io) { context.pendingLogsStore.edit { it.clear() } }

    internal suspend fun settle(entry: PendingLogEntry, result: Outcome<ActivityLogViewDto>) {
        when (logDisposition(entry, result)) {
            LogDisposition.CONFIRMED -> remove(entry.clientUuid)
            LogDisposition.REVIEW -> markDenied(entry.clientUuid, (result as Outcome.Denied).status)
            LogDisposition.RETRY -> Unit
        }
    }
}

internal fun PendingLogEntry.belongsTo(auth: SessionState.Authenticated): Boolean =
    if (ownerId == null) sessionId == auth.sessionId else ownerId == auth.profile.id

internal enum class LogDisposition { CONFIRMED, REVIEW, RETRY }

internal fun logDisposition(entry: PendingLogEntry, result: Outcome<ActivityLogViewDto>) = when (result) {
    is Outcome.Received -> if (result.value.clientUuid == entry.clientUuid &&
        result.value.localDate == entry.localDate && result.value.goalId == entry.goalId &&
        result.value.amount == entry.amount
    ) LogDisposition.CONFIRMED else LogDisposition.RETRY
    is Outcome.Denied -> if (result.status == 401) LogDisposition.RETRY else LogDisposition.REVIEW
    is Outcome.Unavailable, Outcome.Unknown -> LogDisposition.RETRY
}

@Module
@InstallIn(SingletonComponent::class)
object ActivityCleanupModule {
    @Provides
    fun provideCleanup(logs: PendingLogStore): SignOutCleanup = SignOutCleanup { owner ->
        logs.purgeOwner(owner)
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
    override suspend fun doWork(): Result = try {
        drain()
    } catch (cancelled: CancellationException) {
        throw cancelled
    } catch (_: Exception) {
        Result.retry()
    }

    private suspend fun drain(): Result {
        sessions.restoreSession()
        val auth = sessions.state.value as? SessionState.Authenticated ?: return Result.retry()
        val entries = store.ownedBy(auth).filterNot { it.staleDateConflict || it.deniedStatus != null }
        if (entries.isEmpty()) return Result.success()
        val today = sessions.withAuthenticatedCall { token -> api.getToday("Bearer $token") }
        if (today !is Outcome.Received || sessions.state.value != auth) return Result.retry()
        for (entry in entries) {
            if (sessions.state.value != auth) return Result.retry()
            // A foreground retry or discard may have settled this row while Today was loading.
            if (entry !in store.ownedBy(auth)) continue
            if (entry.localDate != today.value.localDate) {
                store.markStaleConflict(entry.clientUuid)
                continue
            }
            if (sessions.state.value != auth) return Result.retry()
            val result = sessions.sendLog(api, entry)
            store.settle(entry, result)
            if (logDisposition(entry, result) == LogDisposition.RETRY) return Result.retry()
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
                ExistingWorkPolicy.APPEND_OR_REPLACE,
                req
            )
        }
    }
}
