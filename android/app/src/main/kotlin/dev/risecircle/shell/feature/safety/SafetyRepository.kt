package dev.risecircle.shell.feature.safety

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.BlockStateResponse
import dev.risecircle.shell.core.network.BlockedListResponse
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.ReportAcceptedResponse
import dev.risecircle.shell.core.network.ReportCreateRequest
import dev.risecircle.shell.core.network.SafetyApi
import dev.risecircle.shell.core.session.SessionManager
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class SafetyRepository @Inject constructor(
    private val api: SafetyApi,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) {
    suspend fun submitReport(
        kind: String,
        targetId: String,
        reason: String
    ): Outcome<ReportAcceptedResponse> = withContext(threads.io) {
        val key = UUID.randomUUID().toString()
        sessions.withAuthenticatedCall { token ->
            api.createReport(
                authorization = "Bearer $token",
                key = key,
                body = ReportCreateRequest(kind = kind, targetId = targetId, reason = reason.trim())
            )
        }
    }

    suspend fun blockPrincipal(principalId: String): Outcome<BlockStateResponse> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.putBlock(authorization = "Bearer $token", principal = principalId)
            }
        }

    suspend fun unblockPrincipal(principalId: String): Outcome<Unit> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.deleteBlock(authorization = "Bearer $token", principal = principalId)
            }
        }

    suspend fun listBlocks(): Outcome<BlockedListResponse> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.listBlocks(authorization = "Bearer $token")
            }
        }
}
