package dev.risecircle.shell.feature.chat

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.realtime.RealtimeClient
import java.util.UUID
import javax.inject.Inject
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch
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

@HiltViewModel
class ChatViewModel @Inject constructor(
    private val repository: ChatRepository,
    private val realtime: RealtimeClient,
    private val dispatchers: AppDispatchers
) : ViewModel() {
    private val _uiState = MutableStateFlow(ChatUiState())
    val uiState: StateFlow<ChatUiState> = _uiState.asStateFlow()

    // Object identity also fences A -> B -> A and late mutations after a denial.
    private class Room(val id: String) {
        val sending = mutableSetOf<String>()
    }
    private val room = MutableStateFlow<Room?>(null)

    init {
        viewModelScope.launch(dispatchers.io) {
            room.collectLatest { active ->
                if (active == null) return@collectLatest
                val stream = "circle:" + active.id
                try {
                    realtime.subscribe(stream)
                    load(active)
                    realtime.hints.collect { hint ->
                        if (hint.stream == stream) load(active)
                    }
                } finally {
                    withContext(NonCancellable) { realtime.unsubscribe(stream) }
                }
            }
        }
    }

    @Synchronized
    fun openCircle(circleId: String) {
        if (circleId.isBlank() || room.value?.id == circleId) return
        _uiState.value = ChatUiState(circleId = circleId, loading = true)
        room.value = Room(circleId)
    }

    @Synchronized
    private fun applyTo(active: Room, outcome: Outcome<*>, change: (ChatUiState) -> ChatUiState) {
        if (room.value !== active) return
        if (outcome is Outcome.Denied) {
            _uiState.value = ChatUiState(circleId = active.id, error = outcome.problem.name)
            room.value = null
        } else {
            _uiState.value = change(_uiState.value)
        }
    }

    suspend fun refresh(circleId: String) {
        val active = room.value
        if (active == null && _uiState.value.circleId == circleId) {
            openCircle(circleId)
        } else if (active?.id == circleId) {
            load(active)
        }
    }

    private suspend fun load(active: Room) {
        if (room.value !== active) return
        val outcome = repository.listMessages(active.id)
        applyTo(active, outcome) { state ->
            when (outcome) {
                is Outcome.Received -> state.copy(
                    loading = false, messages = outcome.value.items.filter { it.circleId == active.id }, error = null
                )
                is Outcome.Unavailable -> state.copy(loading = false, error = "Offline")
                else -> state.copy(loading = false, error = "Unexpected error")
            }
        }
    }

    @Synchronized
    fun send(text: String) {
        val active = room.value ?: return
        val trimmed = text.trim()
        if (trimmed.isEmpty()) return
        val state = _uiState.value
        val existing = state.pending.firstOrNull { it.text == trimmed }
        val message = existing ?: PendingChatMessage(UUID.randomUUID().toString(), trimmed)
        if (!active.sending.add(message.clientUuid)) return
        _uiState.value = state.copy(
            pending = if (existing == null) state.pending + message else state.pending,
            error = null
        )
        viewModelScope.launch(dispatchers.io) {
            if (room.value !== active) return@launch
            val outcome = repository.sendMessage(active.id, trimmed, message.clientUuid)
            applyTo(active, outcome) { current ->
                active.sending.remove(message.clientUuid)
                if (outcome is Outcome.Received && outcome.value.circleId == active.id) {
                    current.copy(
                        pending = current.pending - message,
                        messages = (listOf(outcome.value) + current.messages).distinctBy { it.id }
                    )
                } else {
                    current.copy(error = "Send unconfirmed. Retry with the same message.")
                }
            }
        }
    }

    fun deleteMessage(messageId: String) {
        val active = room.value ?: return
        viewModelScope.launch(dispatchers.io) {
            if (room.value !== active) return@launch
            val outcome = repository.deleteMessage(messageId)
            applyTo(active, outcome) { state ->
                if (outcome is Outcome.Received) {
                    state.copy(messages = state.messages.filterNot { it.id == messageId })
                } else state.copy(error = "Delete unconfirmed.")
            }
        }
    }

    fun react(messageId: String, kind: String?) {
        val active = room.value ?: return
        viewModelScope.launch(dispatchers.io) {
            if (room.value !== active) return@launch
            val outcome = if (kind == null) {
                repository.deleteReaction(messageId)
            } else {
                repository.putReaction(messageId, kind)
            }
            applyTo(active, outcome) { state ->
                if (outcome is Outcome.Received) {
                    val summary = outcome.value
                    state.copy(messages = state.messages.map { msg ->
                        if (msg.id == messageId) {
                            msg.copy(
                                version = summary.version,
                                reactions = summary.reactions,
                                myReaction = summary.myReaction
                            )
                        } else msg
                    })
                } else state.copy(error = "Reaction unconfirmed.")
            }
        }
    }
}
