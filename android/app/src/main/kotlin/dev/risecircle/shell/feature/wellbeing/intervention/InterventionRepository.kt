package dev.risecircle.shell.feature.wellbeing.intervention

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class InterventionRepository @Inject constructor(
    private val api: InterventionsApi,
    private val sessions: SessionManager,
    private val dispatchers: AppDispatchers
) {
    suspend fun saveRules(rules: List<InterventionRuleDto>): Outcome<InterventionRulesResponseDto> =
        withContext(dispatchers.io) {
            sessions.withAuthenticatedCall { token ->
                api.putRules("Bearer $token", InterventionRulesPutDto(rules = rules))
            }
        }

    suspend fun dismissEpisode(episodeId: String): Outcome<EpisodeDismissResponseDto> =
        withContext(dispatchers.io) {
            sessions.withAuthenticatedCall { token ->
                api.dismissEpisode("Bearer $token", episodeId = episodeId)
            }
        }
}
