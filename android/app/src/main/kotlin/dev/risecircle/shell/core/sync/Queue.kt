package dev.risecircle.shell.core.sync

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.*
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.*
import dev.risecircle.shell.core.storage.*
import dev.risecircle.shell.core.storage.Operation
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonObject

/** The queue never owns content. Domain repositories resolve these opaque IDs after authorization. */
data class IntentRef(val operation: UUID, val source: UUID)
data class Command(val path: String, val body: JsonObject, val replayProtected: Boolean)
interface AuthorizedSource {
    suspend fun isCurrent(generation: Generation): Boolean
    suspend fun resolve(generation: Generation, intent: IntentRef): Command?
}

sealed interface SyncState {
    data object Unavailable : SyncState
    data object Loading : SyncState
    data object Denied : SyncState
    data object Error : SyncState
    data class Changed(val operation: UUID, val phase: Phase) : SyncState
}

private const val GEN = "generation"
private const val OP = "operation"

@Singleton
class PendingQueue @Inject internal constructor(
    @ApplicationContext private val context: Context,
    private val threads: AppDispatchers,
    private val vault: Vault
) {
    private data class Binding(
        val generation: Generation, val source: AuthorizedSource, val api: ResourceRepository
    )
    private val mutex = Mutex()
    private val dao by lazy { PrivateStore.open(context, "rise-intents.db").operations() }
    private val work get() = WorkManager.getInstance(context)
    private var current: Binding? = null
    private val mutable = MutableStateFlow<SyncState>(SyncState.Unavailable)
    val state = mutable.asStateFlow()

    /** Called after fresh session validation. Never restore a binding from a saved bundle. */
    suspend fun attach(generation: Generation, source: AuthorizedSource, api: ResourceRepository) =
        withContext(threads.io) {
            mutex.withLock {
                require(source.isCurrent(generation))
                val gen = generation.id.toString()
                if (current?.generation != generation) {
                    detachLocked()
                    for (old in dao.obsolete(gen)) {
                        work.cancelAllWorkByTag("rise:$old").result.get()
                        vault.destroy(old)
                    }
                    dao.removeOthers(gen)
                    dao.interrupted(gen)
                }
                current = Binding(generation, source, api)
                for (id in dao.pending(gen)) schedule(gen, id)
            }
        }

    suspend fun detach() = withContext(threads.io) { mutex.withLock { detachLocked() } }

    private suspend fun detachLocked() {
        val old = current ?: return
        current = null
        mutable.value = SyncState.Unavailable
        val gen = old.generation.id.toString()
        withContext(NonCancellable) {
            try {
                work.cancelAllWorkByTag("rise:$gen").result.get()
            } finally {
                try { dao.clear(gen) } finally { vault.destroy(gen) }
            }
        }
    }

    private fun schedule(gen: String, id: String) {
        val request = OneTimeWorkRequestBuilder<IntentWorker>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setInputData(workDataOf(GEN to gen, OP to id))
            .addTag("rise:$gen").build()
        work.enqueueUniqueWork("rise:$gen:$id", ExistingWorkPolicy.KEEP, request).result.get()
    }

    /** Callers allocate the operation UUID once, before persisting or sending anything. */
    suspend fun enqueue(generation: Generation, ref: IntentRef) = withContext(threads.io) {
        mutex.withLock {
            val binding = checkNotNull(current)
            check(binding.generation == generation && binding.source.isCurrent(generation))
            val gen = generation.id.toString()
            val id = ref.operation.toString()
            val previous = dao.find(gen, id)
            if (previous == null) {
                val encrypted = vault.seal(gen, id, ref.source.toString().encodeToByteArray())
                check(dao.insert(Operation(id, gen, Phase.pending.name, encrypted)) != -1L)
            } else {
                check(vault.open(previous).decodeToString() == ref.source.toString())
                if (previous.state != Phase.pending.name) return@withLock
            }
            schedule(gen, id)
        }
    }

    suspend fun phase(generation: Generation, operation: UUID): Phase? = withContext(threads.io) {
        mutex.withLock {
            if (current?.generation != generation) return@withLock null
            dao.find(generation.id.toString(), operation.toString())?.let { Phase.valueOf(it.state) }
        }
    }

    internal suspend fun deliver(gen: String, id: String) = withContext(threads.io) {
        val binding = mutex.withLock {
            val active = current ?: return@withContext
            if (active.generation.id.toString() != gen ||
                dao.transition(gen, id, "pending", "sending") != 1) return@withContext
            mutable.value = SyncState.Loading
            active
        }
        var sent = false
        var next = Phase.unknown
        var denied = false
        try {
            val row = dao.find(gen, id) ?: return@withContext
            val intent = IntentRef(UUID.fromString(id), UUID.fromString(vault.open(row).decodeToString()))
            val generation = binding.generation
            val source = binding.source
            val command = if (source.isCurrent(generation)) source.resolve(generation, intent) else null
            if (command == null) {
                denied = true
                next = Phase.failed
                return@withContext
            }
            val result = binding.api.write(command.path, intent.operation, command.body,
                command.replayProtected) {
                val valid = source.isCurrent(generation) && mutex.withLock { current === binding }
                if (valid) sent = true
                valid
            }
            next = when (result) {
                is Outcome.Received -> Phase.confirmed
                is Outcome.Denied -> {
                    denied = true
                    Phase.failed
                }
                is Outcome.Unavailable, Outcome.Unknown -> Phase.unknown
            }
        } catch (cancel: CancellationException) {
            if (!sent) next = Phase.pending
            throw cancel
        } catch (_: Exception) {
            // Lost key, corrupt metadata or an unresolved result must never trigger blind replay.
            next = if (sent) Phase.unknown else Phase.failed
        } finally {
            withContext(NonCancellable) {
                mutex.withLock {
                    if (current?.generation == binding.generation &&
                        dao.transition(gen, id, "sending", next.name) == 1) {
                        mutable.value = when {
                            denied -> SyncState.Denied
                            next == Phase.failed -> SyncState.Error
                            else -> SyncState.Changed(UUID.fromString(id), next)
                        }
                    }
                }
            }
        }
    }
}

@HiltWorker
class IntentWorker @AssistedInject constructor(
    @Assisted context: Context, @Assisted params: WorkerParameters,
    private val queue: PendingQueue
) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val gen = inputData.getString(GEN) ?: return Result.failure()
        val id = inputData.getString(OP) ?: return Result.failure()
        return try {
            queue.deliver(gen, id)
            Result.success()
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (_: Exception) {
            Result.failure()
        }
    }
}
