package dev.risecircle.shell.feature.wellbeing.intervention

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.callOutcome
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class InterventionRepository @Inject constructor(
    private val api: InterventionsApi,
    private val dispatchers: AppDispatchers
) {
    suspend fun saveRules(rules: List<InterventionRuleDto>): Outcome<InterventionRulesResponseDto> =
        withContext(dispatchers.io) {
            callOutcome { api.putRules(InterventionRulesPutDto(rules = rules)) }
        }

    suspend fun dismissEpisode(episodeId: String): Outcome<EpisodeDismissResponseDto> =
        withContext(dispatchers.io) {
            callOutcome { api.dismissEpisode(episodeId = episodeId) }
        }
}
