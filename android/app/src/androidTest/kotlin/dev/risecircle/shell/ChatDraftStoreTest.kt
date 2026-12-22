package dev.risecircle.shell

import androidx.test.platform.app.InstrumentationRegistry
import dev.risecircle.shell.core.concurrency.Clock
import dev.risecircle.shell.core.concurrency.RuntimeModule
import dev.risecircle.shell.core.storage.Vault
import dev.risecircle.shell.feature.chat.ChatDraftStore
import dev.risecircle.shell.feature.chat.ChatScope
import dev.risecircle.shell.feature.chat.PendingChatMessage
import java.io.File
import java.time.Instant
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ChatDraftStoreTest {
    @Test fun encryptedReopenKeepsRetryIdentityAndRejectsChangedScope() = runBlocking<Unit>(Dispatchers.IO) {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val key = ChatScope("chat-" + UUID.randomUUID(), "circle", "first-join")
        val dir = File(context.noBackupFilesDir, "fixture-" + UUID.randomUUID())
        val draft = PendingChatMessage(UUID.randomUUID().toString(), "Private fixture for retry")
        var user: String? = key.owner
        var time = Instant.now()
        fun store() = ChatDraftStore({ dir }, Vault(), { user }, RuntimeModule.dispatchers(), Clock { time })
        try {
            store().save(key, draft)
            store().save(key, draft)
            val encrypted = dir.listFiles().orEmpty().single()
            assertFalse(encrypted.readBytes().decodeToString().contains(draft.text))
            assertEquals(listOf(draft), store().restore(key))
            assertTrue(store().restore(key.copy(circle = "other")).isEmpty())
            user = "other-account"
            assertTrue(runCatching { store().restore(key) }.isFailure)
            user = key.owner
            assertTrue(store().restore(key.copy(joinedAt = "rejoined")).isEmpty())
            assertFalse(encrypted.exists())
            store().save(key, draft)
            store().remove(key, draft.clientUuid)
            assertTrue(store().restore(key).isEmpty())
            store().save(key, draft)
            time = time.plusSeconds(90L * 86400)
            assertTrue(store().restore(key).isEmpty())
            store().save(key, draft)
            user = null
            store().prune()
            assertTrue(dir.listFiles().orEmpty().isEmpty())
        } finally {
            dir.listFiles().orEmpty().forEach { it.delete() }
            dir.delete()
            Vault().destroy(key.owner)
        }
    }
}
