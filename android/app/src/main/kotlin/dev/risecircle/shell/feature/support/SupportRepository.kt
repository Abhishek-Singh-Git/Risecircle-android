package dev.risecircle.shell.feature.support

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class SupportRepository @Inject constructor(
    private val api: SupportApi,
    private val sessions: SessionManager,
    private val dispatchers: AppDispatchers
) {
    suspend fun loadSupport(): Outcome<SupportListResponseDto> = withContext(dispatchers.io) {
        sessions.withAuthenticatedCall { token -> api.listSupport("Bearer $token") }
    }

    suspend fun sendNudge(
        contractId: String,
        message: String,
        version: Int,
        effectId: String = UUID.randomUUID().toString()
    ): Outcome<NudgeSendResponseDto> = withContext(dispatchers.io) {
        sessions.withAuthenticatedCall { token ->
            api.sendNudge(
                authorization = "Bearer $token",
                contractId = contractId,
                body = NudgeCreateDto(message = message, version = version, effectId = effectId)
            )
        }
    }
}
