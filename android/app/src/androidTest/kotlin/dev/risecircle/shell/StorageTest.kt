package dev.risecircle.shell

import android.app.Activity
import android.app.Application
import android.content.Context
import android.os.Bundle
import android.os.Parcel
import android.os.Process
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.work.WorkManager
import dagger.hilt.android.EntryPointAccessors
import dev.risecircle.shell.core.network.ResourceRepository
import dev.risecircle.shell.core.storage.*
import dev.risecircle.shell.core.sync.*
import java.io.File
import java.util.UUID
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.first
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

private inline fun <R> PrivateStore.use(block: (PrivateStore) -> R): R =
    try { block(this) } finally { close() }

@RunWith(AndroidJUnit4::class)
class StorageTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val entry = EntryPointAccessors.fromApplication(context, StorageEntry::class.java)
    private val vault = Vault()
    private fun id() = UUID.randomUUID().toString()
    private fun ensureDir(dir: File?) {
        val target = checkNotNull(dir) { "Missing parent directory" }
        check(target.isDirectory || target.mkdirs() || target.isDirectory) {
            "Unable to create directory: ${target.absolutePath}"
        }
    }

    @Test fun populatedUpgradeAndReopen() = runBlocking(Dispatchers.IO) {
        val db = "upgrade-${id()}"
        val gen = id()
        val operation = id()
        val ref = id().encodeToByteArray()
        try {
            // Synthetic pre-index S08 database. Room validates the upgraded schema on open.
            ensureDir(context.getDatabasePath(db).parentFile)
            context.openOrCreateDatabase(db, Context.MODE_PRIVATE, null).use {
                it.execSQL("CREATE TABLE operations(id TEXT NOT NULL PRIMARY KEY, " +
                    "generation TEXT NOT NULL, state TEXT NOT NULL, sealedMetadata BLOB NOT NULL)")
                it.execSQL("INSERT INTO operations VALUES (?,?,?,?)",
                    arrayOf(operation, gen, "sending", vault.seal(gen, operation, ref)))
                it.version = 1
            }
            PrivateStore.open(context, db).use {
                it.operations().interrupted(gen)
                assertTrue(it.operations().pending(gen).isEmpty())
            }
            PrivateStore.open(context, db).use {
                val row = checkNotNull(it.operations().find(gen, operation))
                assertEquals("unknown", row.state)
                assertArrayEquals(ref, vault.open(row))
                assertNull(it.operations().find(id(), operation))
                assertEquals(-1L, it.operations().insert(row))
            }
        } finally {
            vault.destroy(gen)
            context.deleteDatabase(db)
        }
    }

    @Test fun freshIvTamperAndKeyLoss() {
        val gen = id()
        val op = id()
        val clear = id().encodeToByteArray()
        val row = Operation(op, gen, "pending", vault.seal(gen, op, clear))
        val second = vault.seal(gen, op, clear)
        assertFalse(row.sealedMetadata.take(12) == second.take(12))
        assertFalse(row.sealedMetadata.decodeToString().contains(clear.decodeToString()))
        assertTrue(runCatching { vault.open(row.copy(id = id())) }.isFailure)
        second[15] = (second[15].toInt() xor 1).toByte()
        assertTrue(runCatching { vault.open(row.copy(sealedMetadata = second)) }.isFailure)
        vault.destroy(gen)
        assertTrue(runCatching { vault.open(row) }.isFailure)
    }

    @Test fun queuedIntentAcrossProcesses() = runBlocking(Dispatchers.IO) {
        val marker = File(context.noBackupFilesDir, "s08-restart")
        val db = "s08-restart.db"
        val second = InstrumentationRegistry.getArguments().getString("risePhase") == "reopen"
        if (!second) {
            val gen = id()
            val op = id()
            val ref = id()
            PrivateStore.open(context, db).use {
                val row = Operation(op, gen, "pending", vault.seal(gen, op, ref.encodeToByteArray()))
                assertTrue(it.operations().insert(row) > 0)
            }
            // Test-only opaque IDs and a one-way check of the synthetic reference.
            ensureDir(marker.parentFile)
            marker.writeText(listOf(Process.myPid(), gen, op, ref.hashCode()).joinToString(" "))
        } else {
            val (pid, gen, op, expected) = marker.readText().split(" ")
            assertNotEquals(pid.toInt(), Process.myPid())
            PrivateStore.open(context, db).use {
                val dao = it.operations()
                assertNull(dao.find(id(), op))
                val row = checkNotNull(dao.find(gen, op))
                assertEquals("pending", row.state)
                assertEquals(expected.toInt(), vault.open(row).decodeToString().hashCode())
                dao.removeOthers(id())
                assertNull(dao.find(gen, op))
            }
            vault.destroy(gen)
            check(context.deleteDatabase(db))
            check(marker.delete())
        }
    }

    @Test fun duplicateWorkAndGenerationSwitch() = runBlocking(Dispatchers.IO) {
        val queue = entry.queue()
        val api = ResourceRepository("https://unused.invalid/".toHttpUrl(), entry.dispatchers())
        val ref = IntentRef(UUID.randomUUID(), UUID.randomUUID())
        val gen = Generation(UUID.randomUUID())
        val count = AtomicInteger()
        val release = CompletableDeferred<Unit>()
        val source = object : AuthorizedSource {
            override suspend fun isCurrent(generation: Generation) = true
            override suspend fun resolve(generation: Generation, intent: IntentRef): Command? {
                count.incrementAndGet()
                release.await()
                return null
            }
        }
        try {
            queue.attach(gen, source, api)
            coroutineScope { repeat(6) { launch { queue.enqueue(gen, ref) } } }
            val name = "rise:${gen.id}:${ref.operation}"
            val jobs = WorkManager.getInstance(context).getWorkInfosForUniqueWork(name).get()
            assertEquals(1, jobs.size)
            withTimeout(30_000) { while (count.get() == 0) delay(50) }
            release.complete(Unit)
            withTimeout(10_000) { queue.state.first { it is SyncState.Denied } }
            assertEquals(1, count.get())
            assertEquals(Phase.failed, queue.phase(gen, ref.operation))
            queue.attach(Generation(UUID.randomUUID()), source, api)
            assertNull(queue.phase(gen, ref.operation))
            assertTrue(runCatching { queue.enqueue(gen, ref) }.isFailure)
        } finally {
            release.complete(Unit)
            queue.detach()
        }
        val prefs = entry.preferences()
        prefs.setReduceMotion(true)
        assertTrue(prefs.reduceMotion.first())
        prefs.setReduceMotion(false)
    }

    @Test fun savedBundleExcludesIntentMetadata() {
        val app = context.applicationContext as Application
        val canary = id()
        val gen = id()
        val op = id()
        val db = "bundle-$op"
        runBlocking(Dispatchers.IO) {
            PrivateStore.open(context, db).use {
                it.operations().insert(Operation(op, gen, "pending",
                    vault.seal(gen, op, canary.encodeToByteArray())))
            }
        }
        val captured = mutableListOf<ByteArray>()
        val watcher = object : Application.ActivityLifecycleCallbacks {
            override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) {
                if (activity !is MainActivity) return
                val parcel = Parcel.obtain()
                try {
                    parcel.writeBundle(state)
                    captured.add(parcel.marshall())
                } finally { parcel.recycle() }
            }
            override fun onActivityCreated(activity: Activity, state: Bundle?) {}
            override fun onActivityStarted(activity: Activity) {}
            override fun onActivityResumed(activity: Activity) {}
            override fun onActivityPaused(activity: Activity) {}
            override fun onActivityStopped(activity: Activity) {}
            override fun onActivityDestroyed(activity: Activity) {}
        }
        app.registerActivityLifecycleCallbacks(watcher)
        try {
            ActivityScenario.launch(MainActivity::class.java).use { it.recreate() }
            assertTrue(captured.isNotEmpty())
            for (bytes in captured) for (value in listOf(gen, op, canary)) {
                assertFalse(bytes.decodeToString().contains(value))
                assertFalse(String(bytes, Charsets.UTF_16LE).contains(value))
            }
        } finally {
            app.unregisterActivityLifecycleCallbacks(watcher)
            vault.destroy(gen)
            context.deleteDatabase(db)
        }
    }
}
