package dev.risecircle.shell.feature.rankings

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class RankingsRepository @Inject constructor(
    private val api: RankingsApi,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) {
    suspend fun getRankings(
        circleId: String,
        week: String? = null,
        format: String = "individual"
    ): Outcome<RankingsResponseDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token ->
            api.getRankings("Bearer $token", circleId, week, format)
        }
    }

    suspend fun listWeeks(circleId: String): Outcome<WeeksListResponseDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token -> api.listWeeks("Bearer $token", circleId) }
        }

    suspend fun getProgression(): Outcome<ProgressionDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.getProgression("Bearer $token") }
    }

    suspend fun getDailyScore(scoreDate: String, circleId: String): Outcome<DailyScoreDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.getDailyScore("Bearer $token", scoreDate, circleId)
            }
        }

    suspend fun listTeamInvites(): Outcome<TeamInvitesResponseDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.listTeamInvites("Bearer $token") }
    }

    suspend fun decideTeamInvite(inviteId: String, decision: String): Outcome<TeamInviteDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.decideTeamInvite(
                    "Bearer $token",
                    inviteId,
                    TeamInviteDecisionRequestDto(decision)
                )
            }
        }
}
