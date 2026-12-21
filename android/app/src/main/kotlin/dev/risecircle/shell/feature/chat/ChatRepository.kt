package dev.risecircle.shell.feature.chat

import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class ChatRepository @Inject constructor(
    private val api: ChatApi,
    private val sessions: SessionManager
) {
    suspend fun listMessages(circleId: String, limit: Int = 30): Outcome<MessageListResponseDto> =
        sessions.withAuthenticatedCall { token -> api.listMessages("Bearer $token", circleId, limit) }

    suspend fun sendMessage(
        circleId: String,
        text: String,
        clientUuid: String
    ): Outcome<MessageViewDto> = sessions.withAuthenticatedCall { token ->
        api.sendMessage("Bearer $token", circleId, MessageCreateRequestDto(text = text, clientUuid = clientUuid))
    }

    suspend fun deleteMessage(messageId: String): Outcome<Unit> =
        sessions.withAuthenticatedCall { token -> api.deleteMessage("Bearer $token", messageId) }

    suspend fun putReaction(messageId: String, kind: String): Outcome<ReactionSummaryResponseDto> =
        sessions.withAuthenticatedCall { token ->
            api.putReaction("Bearer $token", messageId, ReactionPutRequestDto(kind = kind))
        }

    suspend fun deleteReaction(messageId: String): Outcome<ReactionSummaryResponseDto> =
        sessions.withAuthenticatedCall { token -> api.deleteReaction("Bearer $token", messageId) }
}
