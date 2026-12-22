package dev.risecircle.shell.feature.recovery

import android.content.Context
import android.os.SystemClock
import android.provider.Settings
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

@HiltViewModel
internal class RecoveryViewModel @Inject constructor(
    @ApplicationContext private val context: Context,
    private val store: RecoveryStore,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) : ViewModel() {
    private var boot = -1L
    private val engine = RecoveryController(SystemClock::elapsedRealtime) { boot }
    val state = engine.state
    private val ready = MutableStateFlow(false)
    val loaded = ready.asStateFlow()
    private val warning = MutableStateFlow<String?>(null)
    val error = warning.asStateFlow()
    private val writes = Mutex()
    private var owner: String? = null
    private var restoring = false

    fun clearWarning() { warning.value = null }

    fun load(reduced: Boolean) {
        val id = (sessions.state.value as? SessionState.Authenticated)?.sessionId ?: return
        if (owner == id && ready.value) { tick(); return }
        if (restoring) return
        warning.value = null
        restoring = true
        ready.value = false
        owner = id
        engine.cancel()
        viewModelScope.launch {
            try {
                boot = withContext(threads.io) {
                    Settings.Global.getInt(context.contentResolver, Settings.Global.BOOT_COUNT, -1).toLong()
                }
                val saved = store.forSession(id)
                if (id != owner) return@launch
                engine.restore(saved, reduced)
                ready.value = true
                if (saved.sessionId != null && (state.value is RecoveryState.Completed || state.value == RecoveryState.Idle)) persist()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                warning.value = "Couldn’t restore this session. Try again."
            } finally {
                restoring = false
            }
        }
    }

    fun tick() {
        val before = state.value
        engine.tick()
        if (before != state.value && state.value is RecoveryState.Completed) persist()
    }

    fun breathe(reduced: Boolean) { engine.startBreathing(reduced); persist() }
    fun focus() { engine.startFocus(); persist() }
    fun cancel() { engine.cancel(); persist() }
    fun pauseOrResume() {
        val current = state.value
        if ((current is RecoveryState.FocusTimer && current.paused) ||
            (current is RecoveryState.Breathing && current.pausedElapsedMs != null)) engine.resume()
        else engine.pause()
        persist()
    }

    private fun persist() {
        val current = state.value
        val id = owner ?: return
        viewModelScope.launch {
            withContext(NonCancellable) {
                writes.withLock {
                    if ((sessions.state.value as? SessionState.Authenticated)?.sessionId != id) return@withLock
                    try {
                        store.record(id, current, boot)
                        warning.value = null
                    } catch (_: Exception) {
                        warning.value = "Couldn’t save this change on this device."
                    }
                }
            }
        }
    }
}
