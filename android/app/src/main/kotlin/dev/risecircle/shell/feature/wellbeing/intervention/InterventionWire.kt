package dev.risecircle.shell.feature.wellbeing.intervention

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import retrofit2.http.Body
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path

@Serializable
data class InterventionRuleDto(
    @SerialName("app_package") val appPackage: String,
    @SerialName("daily_budget_minutes") val dailyBudgetMinutes: Int,
    val enabled: Boolean = true
)

@Serializable
data class InterventionRulesPutDto(
    val rules: List<InterventionRuleDto>
)

@Serializable
data class InterventionRulesResponseDto(
    val rules: List<InterventionRuleDto>
)

@Serializable
data class EpisodeDismissResponseDto(
    @SerialName("episode_id") val episodeId: String,
    @SerialName("dismissed_at") val dismissedAt: String
)

interface InterventionsApi {
    @PUT("/v1/me/intervention-rules")
    suspend fun putRules(@Body body: InterventionRulesPutDto): InterventionRulesResponseDto

    @POST("/v1/episodes/{episodeId}/dismiss")
    suspend fun dismissEpisode(@Path("episodeId") episodeId: String): EpisodeDismissResponseDto
}
