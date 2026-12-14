package dev.risecircle.shell.feature.challenges

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class ChallengesRepository @Inject constructor(
    private val api: ChallengesApi,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) {
    suspend fun createChallenge(
        circleId: String,
        request: ChallengeCreateRequestDto
    ): Outcome<ChallengeViewDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token ->
            api.createChallenge("Bearer $token", circleId, request)
        }
    }

    suspend fun listMyChallenges(): Outcome<ChallengeListResponseDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token ->
            api.listMyChallenges("Bearer $token")
        }
    }

    suspend fun getAttempt(attemptId: String): Outcome<AttemptViewDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token ->
            api.getAttempt("Bearer $token", attemptId)
        }
    }

    suspend fun decideAttempt(
        attemptId: String,
        choice: String,
        goalId: String? = null
    ): Outcome<AttemptViewDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token ->
            api.decideAttempt(
                "Bearer $token",
                attemptId,
                AttemptDecisionRequestDto(choice = choice, goalId = goalId)
            )
        }
    }
}
