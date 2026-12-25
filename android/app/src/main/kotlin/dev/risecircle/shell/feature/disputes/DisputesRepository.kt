package dev.risecircle.shell.feature.disputes

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class DisputesRepository @Inject constructor(
    private val api: DisputesApi,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) {
    suspend fun openDispute(attemptId: String, statement: String): Outcome<DisputeViewDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.openDispute("Bearer $token", attemptId, DisputeOpenRequestDto(statement))
            }
        }

    suspend fun findByAttempt(attemptId: String): Outcome<DisputeViewDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token -> api.findByAttempt("Bearer $token", attemptId) }
        }

    suspend fun getDispute(caseId: String): Outcome<DisputeViewDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.getDispute("Bearer $token", caseId) }
    }

    suspend fun putStatement(caseId: String, statement: String): Outcome<DisputeViewDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.putStatement("Bearer $token", caseId, DisputeStatementRequestDto(statement))
            }
        }
}
