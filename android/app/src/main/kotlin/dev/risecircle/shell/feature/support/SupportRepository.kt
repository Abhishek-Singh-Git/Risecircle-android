package dev.risecircle.shell.feature.support

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.callOutcome
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class SupportRepository @Inject constructor(
    private val api: SupportApi,
    private val dispatchers: AppDispatchers
) {
    suspend fun loadSupport(): Outcome<SupportListResponseDto> = withContext(dispatchers.io) {
        callOutcome { api.listSupport() }
    }

    suspend fun sendNudge(
        contractId: String,
        message: String,
        version: Int,
        effectId: String = UUID.randomUUID().toString()
    ): Outcome<NudgeSendResponseDto> = withContext(dispatchers.io) {
        callOutcome {
            api.sendNudge(
                contractId = contractId,
                body = NudgeCreateDto(message = message, version = version, effectId = effectId)
            )
        }
    }
}
