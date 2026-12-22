package dev.risecircle.shell

import android.app.Application
import android.app.NotificationManager
import android.content.Intent
import android.os.Bundle
import android.os.StrictMode
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.hilt.work.HiltWorkerFactory
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.work.Configuration
import dagger.hilt.android.AndroidEntryPoint
import dagger.hilt.android.HiltAndroidApp
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.navigation.AppGraph
import dev.risecircle.shell.core.push.InboxActions
import dev.risecircle.shell.core.push.NotificationChannels
import dev.risecircle.shell.core.push.PushRepository
import dev.risecircle.shell.core.push.PushSyncWorker
import dev.risecircle.shell.core.push.inboxId
import dev.risecircle.shell.core.realtime.RealtimeClient
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.RiseTheme
import dev.risecircle.shell.core.usage.UsageReader
import dev.risecircle.shell.feature.chat.ChatDraftStore
import dev.risecircle.shell.feature.consent.ConsentRepository
import dev.risecircle.shell.feature.consent.ConsentRevokeWorker
import dev.risecircle.shell.feature.recovery.RecoveryStore
import dev.risecircle.shell.feature.today.PendingLogStore
import dev.risecircle.shell.feature.today.PendingLogSyncWorker
import java.util.concurrent.atomic.AtomicInteger
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch

@HiltAndroidApp
class ShellApplication : Application(), Configuration.Provider {
    @Inject lateinit var factory: HiltWorkerFactory
    @Inject lateinit var realtime: RealtimeClient
    @Inject lateinit var sessions: SessionManager
    @Inject lateinit var threads: AppDispatchers
    @Inject internal lateinit var inbox: InboxActions
    @Inject internal lateinit var drafts: ChatDraftStore
    @Inject lateinit var push: PushRepository
    @Inject lateinit var logs: PendingLogStore
    @Inject lateinit var agreements: ConsentRepository
    @Inject lateinit var recovery: RecoveryStore
    @Inject lateinit var usage: UsageReader
    private var observer: Job? = null

    // Owned by the process so rotation cannot cancel refresh-token rotation or rebind twice.
    internal fun startSession() {
        if (observer != null) return
        observer = CoroutineScope(SupervisorJob() + threads.io).launch {
            sessions.restoreSession()
            var previous: SessionState.Authenticated? = null
            sessions.state.collect { session ->
                if (session is SessionState.Authenticated) {
                    PushSyncWorker.enqueueCurrentToken(this@ShellApplication)
                } else {
                    realtime.clearSession()
                    inbox.clearTarget()
                    getSystemService(NotificationManager::class.java)?.cancelAll()
                }
                try {
                    drafts.prune()
                    if (session is SessionState.SignedOut) push.clearLocalPushState()
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    // Never stop session observation on storage failure. Access still requires the same scope.
                }
                if (session is SessionState.Authenticated) {
                    observeStorage {
                        if (agreements.pendingRevocations().isNotEmpty()) {
                            ConsentRevokeWorker.enqueuePriority(this@ShellApplication)
                        }
                    }
                    observeStorage {
                        if (logs.ownedBy(session).isNotEmpty()) PendingLogSyncWorker.enqueueDrain(this@ShellApplication)
                    }
                    previous = session
                } else if (session is SessionState.SignedOut) {
                    val former = previous
                    // An authentication failure alone must never discard unsent activity.
                    if (former != null && (session.pendingRemoteLogout || session.notice == null)) {
                        observeStorage { logs.purgeOwner(former) }
                    }
                    if (former != null || session.pendingRemoteLogout) {
                        observeStorage { recovery.purgeAllOnLogout() }
                        observeStorage { usage.purgeOnRevocation(former?.sessionId) }
                    }
                    previous = null
                }
            }
        }
    }

    private suspend fun observeStorage(action: suspend () -> Unit) {
        try {
            action()
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            // A locked store can be revisited after unlock. Never clear an unreadable queue.
        }
    }

    override val workManagerConfiguration: Configuration
        get() = Configuration.Builder().setWorkerFactory(factory).build()
}

@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    @Inject lateinit var graph: AppGraph
    private val tappedItem = MutableStateFlow<String?>(null)

    val mainThreadViolations = AtomicInteger()
    private var previousPolicy: StrictMode.ThreadPolicy? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = application as ShellApplication
        app.startSession()
        if (savedInstanceState == null) acceptTap(intent)
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) {
                launch {
                    app.sessions.state.collectLatest { state ->
                        if (state is SessionState.Authenticated) {
                            app.realtime.startForeground()
                            try {
                                awaitCancellation()
                            } finally {
                                app.realtime.stopForeground()
                            }
                        }
                    }
                }
                combine(app.sessions.state, tappedItem) { state, id ->
                    if (state is SessionState.Authenticated) id else null
                }.collectLatest { id ->
                    if (id != null) {
                        app.inbox.resolveTap(id)
                        tappedItem.compareAndSet(id, null)
                    }
                }
            }
        }
        enableEdgeToEdge()
        setContent {
            RiseTheme { graph.Root() }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        acceptTap(intent)
    }

    private fun acceptTap(intent: Intent) {
        if (intent.action == NotificationChannels.OPEN_INBOX) {
            tappedItem.value = inboxId(intent.identifier)
        }
    }

    override fun onResume() {
        super.onResume()
        previousPolicy = StrictMode.getThreadPolicy()
        val counter = mainThreadViolations
        StrictMode.setThreadPolicy(
            StrictMode.ThreadPolicy.Builder()
                .detectDiskReads().detectDiskWrites().detectNetwork()
                .penaltyListener(mainExecutor) { counter.incrementAndGet() }
                .build()
        )
    }

    override fun onPause() {
        previousPolicy?.let { StrictMode.setThreadPolicy(it) }
        previousPolicy = null
        super.onPause()
    }
}
