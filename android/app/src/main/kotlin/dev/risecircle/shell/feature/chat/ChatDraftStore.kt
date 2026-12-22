package dev.risecircle.shell.feature.chat

import android.content.Context
import android.util.AtomicFile
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.concurrency.Clock
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.storage.Operation
import dev.risecircle.shell.core.storage.Vault
import java.io.File
import java.security.MessageDigest
import java.util.Base64
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

private const val MAX_AGE_SECONDS = 90L * 24 * 60 * 60

private fun fingerprint(value: String): String = Base64.getUrlEncoder().withoutPadding()
    .encodeToString(MessageDigest.getInstance("SHA-256").digest(value.encodeToByteArray()))

internal fun SessionState.Authenticated.draftOwner() = "chat-" + fingerprint(profile.id + "/" + sessionId)

// A fresh membership must never inherit a previous visit to the same circle.
internal data class ChatScope(val owner: String, val circle: String, val joinedAt: String) {
    val prefix = owner + "." + fingerprint(circle) + "."
    val epoch = prefix + fingerprint(joinedAt) + "."
}

@Serializable
private data class SavedSend(val text: String, val created: Long)

// Only explicitly submitted, unconfirmed messages. No received messages or credentials.
@Singleton
internal class ChatDraftStore(
    directoryProvider: () -> File,
    private val vault: Vault,
    private val owner: () -> String?,
    private val threads: AppDispatchers,
    private val clock: Clock
) {
    @Inject constructor(
        @ApplicationContext context: Context, vault: Vault, sessions: SessionManager,
        threads: AppDispatchers, clock: Clock
    ) : this({ File(context.noBackupFilesDir, "pending-chat") }, vault,
        { (sessions.state.value as? SessionState.Authenticated)?.draftOwner() }, threads, clock)

    private val lock = Mutex()
    private val directory by lazy(directoryProvider)

    private suspend fun <T> access(block: () -> T): T = withContext(threads.io) {
        lock.withLock { block() }
    }

    suspend fun prune() = access {
        val keep = owner()
        val cutoff = clock.now().epochSecond - MAX_AGE_SECONDS
        val files = directory.listFiles().orEmpty()
        for (file in files) {
            val generation = file.name.substringBefore('.')
            if (generation != keep || file.lastModified() / 1000 <= cutoff) file.delete()
        }
        files.map { it.name.substringBefore('.') }.distinct().filter {
            it != keep && it.startsWith("chat-")
        }.forEach { vault.destroy(it) }
    }

    suspend fun save(key: ChatScope, message: PendingChatMessage) = access {
        check(owner() == key.owner)
        val name = key.epoch + UUID.fromString(message.clientUuid)
        val file = AtomicFile(File(directory, name))
        // Retries keep both the same client UUID and the original retention deadline.
        if (!file.baseFile.exists()) {
            val payload = Json.encodeToString(SavedSend(message.text, clock.now().epochSecond)).encodeToByteArray()
            val sealed = try { vault.seal(key.owner, name, payload) } finally { payload.fill(0) }
            check(directory.isDirectory || directory.mkdirs())
            val out = file.startWrite()
            try {
                out.write(sealed)
                file.finishWrite(out)
                check(file.baseFile.exists())
            } catch (failure: Exception) {
                file.failWrite(out)
                throw failure
            }
        }
        Unit
    }

    suspend fun restore(key: ChatScope): List<PendingChatMessage> = access {
        check(owner() == key.owner)
        val now = clock.now().epochSecond
        val restored = mutableListOf<Pair<Long, PendingChatMessage>>()
        for (file in directory.listFiles().orEmpty()) {
            val name = file.name
            if (!name.startsWith(key.prefix)) continue
            if (!name.startsWith(key.epoch)) {
                file.delete()
                continue
            }
            val id = name.removePrefix(key.epoch)
            if (id.length != 36 || UUID.fromString(id).toString() != id) continue
            val row = Operation(name, key.owner, "pending", AtomicFile(file).readFully())
            val bytes = vault.open(row)
            val draft = try { Json.decodeFromString<SavedSend>(bytes.decodeToString()) } finally { bytes.fill(0) }
            if (now - draft.created in 0L until MAX_AGE_SECONDS) {
                restored.add(draft.created to PendingChatMessage(id, draft.text))
            } else file.delete()
        }
        restored.sortedBy { it.first }.map { it.second }
    }

    suspend fun remove(key: ChatScope, clientId: String) = access {
        AtomicFile(File(directory, key.epoch + UUID.fromString(clientId))).delete()
    }

    suspend fun discard(key: ChatScope) = access {
        directory.listFiles().orEmpty().filter { it.name.startsWith(key.epoch) }.forEach { it.delete() }
    }
}
