package dev.risecircle.shell.feature.rituals

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class RitualsRepository @Inject constructor(
    private val api: RitualsApi,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) {
    suspend fun listMyRituals(): Outcome<RitualsListResponseDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.listMyRituals("Bearer $token") }
    }

    suspend fun decideRitual(ritualId: String, decision: String): Outcome<RitualDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.decideRitual("Bearer $token", ritualId, RitualDecisionRequestDto(decision))
            }
        }

    suspend fun cancelRitual(ritualId: String): Outcome<RitualDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.cancelRitual("Bearer $token", ritualId) }
    }

    suspend fun checkIn(occurrenceId: String): Outcome<CheckinDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.checkIn("Bearer $token", occurrenceId) }
    }
}
