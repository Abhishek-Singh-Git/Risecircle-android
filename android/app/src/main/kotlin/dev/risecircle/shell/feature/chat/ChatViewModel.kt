package dev.risecircle.shell.feature.chat

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.realtime.RealtimeClient
import java.util.UUID
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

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

    fun openCircle(circleId: String) {
        _uiState.update { it.copy(circleId = circleId, loading = true, error = null) }
        viewModelScope.launch(dispatchers.io) {
            realtime.subscribe("circle:$circleId")
            refresh(circleId)
            realtime.hints.collect { hint ->
                if (hint.stream == "circle:$circleId") {
                    refresh(circleId)
                }
            }
        }
    }

    suspend fun refresh(circleId: String) {
        when (val outcome = repository.listMessages(circleId)) {
            is Outcome.Received -> _uiState.update {
                it.copy(loading = false, messages = outcome.value.items, error = null)
            }
            is Outcome.Denied -> _uiState.update {
                it.copy(loading = false, error = outcome.problem.name)
            }
            is Outcome.Unavailable -> _uiState.update {
                it.copy(loading = false, error = "Offline")
            }
            Outcome.Unknown -> _uiState.update {
                it.copy(loading = false, error = "Unexpected error")
            }
        }
    }

    fun send(text: String) {
        val circleId = _uiState.value.circleId
        val trimmed = text.trim()
        if (circleId.isBlank() || trimmed.isEmpty()) return
        val clientUuid = UUID.randomUUID().toString()
        _uiState.update {
            it.copy(pending = it.pending + PendingChatMessage(clientUuid, trimmed), error = null)
        }
        viewModelScope.launch(dispatchers.io) {
            when (val outcome = repository.sendMessage(circleId, trimmed, clientUuid)) {
                is Outcome.Received -> {
                    _uiState.update { state ->
                        state.copy(
                            pending = state.pending.filterNot { it.clientUuid == clientUuid },
                            messages = (listOf(outcome.value) + state.messages).distinctBy { it.id }
                        )
                    }
                }
                is Outcome.Denied -> {
                    _uiState.update { state ->
                        state.copy(
                            pending = state.pending.filterNot { it.clientUuid == clientUuid },
                            error = outcome.problem.name
                        )
                    }
                }
                is Outcome.Unavailable, Outcome.Unknown -> {
                    _uiState.update { it.copy(error = "Message queued/retryable") }
                }
            }
        }
    }

    fun deleteMessage(messageId: String) {
        viewModelScope.launch(dispatchers.io) {
            if (repository.deleteMessage(messageId) is Outcome.Received) {
                _uiState.update { state ->
                    state.copy(messages = state.messages.filterNot { it.id == messageId })
                }
            }
        }
    }

    fun react(messageId: String, kind: String?) {
        viewModelScope.launch(dispatchers.io) {
            val outcome = if (kind == null) {
                repository.deleteReaction(messageId)
            } else {
                repository.putReaction(messageId, kind)
            }
            if (outcome is Outcome.Received) {
                val summary = outcome.value
                _uiState.update { state ->
                    state.copy(
                        messages = state.messages.map { msg ->
                            if (msg.id == messageId) {
                                msg.copy(
                                    version = summary.version,
                                    reactions = summary.reactions,
                                    myReaction = summary.myReaction
                                )
                            } else {
                                msg
                            }
                        }
                    )
                }
            }
        }
    }
}
