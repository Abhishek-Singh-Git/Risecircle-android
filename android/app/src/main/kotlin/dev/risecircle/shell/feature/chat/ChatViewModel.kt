package dev.risecircle.shell.feature.chat

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.realtime.RealtimeClient
import dev.risecircle.shell.core.realtime.RealtimeConnectionState
import java.util.UUID
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.merge
import kotlinx.coroutines.flow.onStart
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

data class PendingChatMessage(
    val clientUuid: String,
    val text: String
)

data class ChatUiState(
    val circleId: String = "",
    val loading: Boolean = false,
    val messages: List<MessageViewDto> = emptyList(),
    val pending: List<PendingChatMessage> = emptyList(),
    val error: String? = null
)

internal fun validMessage(text: String): Boolean =
    text.isNotBlank() && text.codePointCount(0, text.length) <= 2000

internal data class ChatControls(
    val draft: String = "",
    val authorized: Boolean = false,
    val sending: Set<String> = emptySet(),
    val acting: Set<String> = emptySet(),
    val storageWarning: String? = null
)

@HiltViewModel
class ChatViewModel @Inject constructor(
    private val repository: ChatRepository,
    private val realtime: RealtimeClient,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(ChatUiState())
    val uiState: StateFlow<ChatUiState> = _uiState.asStateFlow()

    @Inject internal lateinit var drafts: ChatDraftStore
    private val controls = MutableStateFlow(ChatControls())
    internal val editor = controls.asStateFlow()
    internal val connection = realtime.connectionState

    // Identity fences A -> B -> A and late reads or actions after loss of access.
    private class Room(val id: String, val scope: ChatScope?, val epoch: Long) {
        val reads = Mutex()
        var restored = false
        var revision = 0L
    }
    private val room = MutableStateFlow<Room?>(null)
    private var draftScope: ChatScope? = null

    init {
        viewModelScope.launch(dispatchers.io) {
            realtime.accessLoss.collect { epoch ->
                room.value?.let { if (epoch > it.epoch) deny(it) }
            }
        }
        viewModelScope.launch(dispatchers.io) {
            room.collectLatest { active ->
                if (active == null) return@collectLatest
                val stream = "circle:" + active.id
                try {
                    realtime.subscribe(stream)
                    if (active.epoch != realtime.accessLoss.value) {
                        deny(active)
                        return@collectLatest
                    }
                    val changes = realtime.hints.filter { it.stream == stream }.map { Unit }
                    val reconnects = connection.drop(1).filter {
                        it == RealtimeConnectionState.Connected
                    }.map { Unit }
                    val repairs = realtime.snapshots.drop(1).map { Unit }
                    merge(changes, reconnects, repairs).onStart { emit(Unit) }.conflate().collect { load(active) }
                } finally {
                    withContext(NonCancellable) { realtime.unsubscribe(stream) }
                }
            }
        }
    }

    @Synchronized
    fun openCircle(circleId: String) {
        if (circleId.isBlank() || room.value?.id == circleId) return
        start(circleId, null)
    }

    @Synchronized
    internal fun enter(scope: ChatScope) {
        if (room.value?.scope != scope) start(scope.circle, scope)
    }

    private fun start(id: String, scope: ChatScope?) {
        val draft = if (scope != null && draftScope == scope) controls.value.draft else ""
        draftScope = scope
        controls.value = ChatControls(draft = draft)
        _uiState.value = ChatUiState(circleId = id, loading = true)
        room.value = Room(id, scope, realtime.accessLoss.value)
    }

    @Synchronized
    internal fun pause() {
        room.value = null
        controls.value = ChatControls(draft = controls.value.draft)
        _uiState.value = ChatUiState()
    }

    @Synchronized
    internal fun loseMembership() {
        val old = draftScope
        pause()
        controls.value = ChatControls()
        draftScope = null
        if (old != null) viewModelScope.launch(dispatchers.io) { storage { drafts.discard(old) } }
    }

    @Synchronized
    private fun deny(active: Room) {
        if (room.value !== active) return
        loseMembership()
        _uiState.value = ChatUiState(circleId = active.id, error = "Chat access couldn’t be confirmed.")
    }

    @Synchronized
    private fun applyTo(active: Room, outcome: Outcome<*>, change: (ChatUiState) -> ChatUiState) {
        if (room.value !== active) return
        if (active.epoch != realtime.accessLoss.value || outcome is Outcome.Denied) {
            deny(active)
        } else _uiState.value = change(_uiState.value)
    }

    suspend fun refresh(circleId: String) {
        val active = room.value
        if (active?.id == circleId) load(active)
    }

    private suspend fun <T> storage(block: suspend () -> T): T? = try {
        block()
    } catch (cancelled: CancellationException) {
        throw cancelled
    } catch (_: Exception) {
        null
    }

    private suspend fun load(active: Room) = active.reads.withLock {
        if (room.value !== active) return@withLock
        val revision = synchronized(this) { active.revision }
        val outcome = repository.listMessages(active.id, limit = chatPageSize)
        val key = active.scope
        val restore = !active.restored && key != null && outcome is Outcome.Received
        val pending = if (restore && key != null) storage { drafts.restore(key) } else emptyList()
        applyTo(active, outcome) { state ->
            when {
                revision != active.revision -> state
                outcome is Outcome.Received -> {
                    active.restored = pending != null
                    controls.value = controls.value.copy(
                        authorized = true,
                        storageWarning = if (pending == null) "Couldn’t recover pending sends. Refresh before sending."
                            else null
                    )
                    state.copy(
                        loading = false,
                        messages = outcome.value.items.filter { it.circleId == active.id }.distinctBy { it.id },
                        pending = (state.pending + pending.orEmpty()).distinctBy { it.clientUuid },
                        error = null
                    )
                }
                else -> state.copy(loading = false, error = "Can’t refresh right now. Messages may be out of date.")
            }
        }
    }

    @Synchronized
    internal fun edit(text: String) {
        if (controls.value.authorized) controls.value = controls.value.copy(draft = text)
    }

    @Synchronized
    fun send(text: String) {
        val active = room.value ?: return
        val trimmed = text.trim()
        if (!validMessage(text) || !controls.value.authorized || !active.restored) return
        val state = _uiState.value
        val existing = state.pending.firstOrNull { it.text == trimmed }
        val message = existing ?: PendingChatMessage(UUID.randomUUID().toString(), trimmed)
        val id = message.clientUuid
        val current = controls.value
        if (id in current.sending) return
        controls.value = current.copy(sending = current.sending + id,
            draft = if (current.draft.trim() == trimmed) "" else current.draft)
        _uiState.value = state.copy(
            pending = if (existing == null) state.pending + message else state.pending, error = null
        )
        viewModelScope.launch(dispatchers.io) {
            val key = active.scope
            if (key != null && storage { drafts.save(key, message) } == null) {
                applyTo(active, Outcome.Unknown) {
                    controls.value = controls.value.copy(sending = controls.value.sending - id)
                    it.copy(error = "Not sent. This device couldn’t save the message for retry.")
                }
                return@launch
            }
            if (room.value !== active) return@launch
            val outcome = repository.sendMessage(active.id, trimmed, id)
            val confirmed = (outcome as? Outcome.Received)?.value?.takeIf { it.circleId == active.id }
            val cleaned = confirmed == null || key == null || storage { drafts.remove(key, id) } != null
            applyTo(active, outcome) { latest ->
                controls.value = controls.value.copy(sending = controls.value.sending - id)
                if (confirmed != null) {
                    active.revision++
                    latest.copy(
                        pending = latest.pending - message,
                        messages = (listOf(confirmed) + latest.messages).distinctBy { it.id },
                        error = if (cleaned) null else "Sent, but this device couldn’t clear the pending copy."
                    )
                } else {
                    latest.copy(error = "Send unconfirmed. Retry keeps the same message ID.")
                }
            }
        }
    }

    @Synchronized
    internal fun dismissPending(message: PendingChatMessage) {
        val active = room.value ?: return
        val id = message.clientUuid
        if (message !in _uiState.value.pending || id in controls.value.sending) return
        controls.value = controls.value.copy(sending = controls.value.sending + id)
        viewModelScope.launch(dispatchers.io) {
            val key = active.scope
            val removed = key == null || storage { drafts.remove(key, id) } != null
            applyTo(active, Outcome.Unknown) {
                controls.value = controls.value.copy(sending = controls.value.sending - id)
                if (removed) it.copy(pending = it.pending - message, error = null)
                else it.copy(error = "Couldn’t clear this pending message.")
            }
        }
    }

    @Synchronized
    private fun beginAction(messageId: String): Room? {
        val active = room.value ?: return null
        val state = controls.value
        if (!state.authorized || messageId in state.acting ||
            _uiState.value.messages.none { it.id == messageId }) return null
        controls.value = state.copy(acting = state.acting + messageId)
        return active
    }

    fun deleteMessage(messageId: String) {
        val active = beginAction(messageId) ?: return
        viewModelScope.launch(dispatchers.io) {
            if (room.value !== active) return@launch
            val outcome = repository.deleteMessage(messageId)
            applyTo(active, outcome) { state ->
                controls.value = controls.value.copy(acting = controls.value.acting - messageId)
                if (outcome is Outcome.Received) {
                    active.revision++
                    state.copy(messages = state.messages.filterNot { it.id == messageId }, error = null)
                } else state.copy(error = "Delete unconfirmed. Refresh to check.")
            }
        }
    }

    fun react(messageId: String, kind: String?) {
        if (kind != null && kind !in reactionLabels) return
        val active = beginAction(messageId) ?: return
        viewModelScope.launch(dispatchers.io) {
            if (room.value !== active) return@launch
            val outcome = if (kind == null) repository.deleteReaction(messageId)
                else repository.putReaction(messageId, kind)
            applyTo(active, outcome) { state ->
                controls.value = controls.value.copy(acting = controls.value.acting - messageId)
                if (outcome is Outcome.Received && outcome.value.messageId == messageId) {
                    active.revision++
                    val summary = outcome.value
                    state.copy(messages = state.messages.map { msg ->
                        if (msg.id == messageId && msg.version <= summary.version) {
                            msg.copy(version = summary.version, reactions = summary.reactions,
                                myReaction = summary.myReaction)
                        } else msg
                    }, error = null)
                } else state.copy(error = "Reaction unconfirmed. Refresh to check.")
            }
        }
    }
}

internal const val chatPageSize = 50

internal val reactionLabels = mapOf("heart" to "Heart", "clap" to "Clap", "thumbs_up" to "Thumbs up")
