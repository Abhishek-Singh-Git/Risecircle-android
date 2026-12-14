package dev.risecircle.shell.feature.wellbeing.intervention

import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.network.TestTransportTrust
import dev.risecircle.shell.core.network.originRetrofit
import javax.inject.Singleton
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.Header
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
    suspend fun putRules(
        @Header("Authorization") authorization: String,
        @Body body: InterventionRulesPutDto
    ): Response<InterventionRulesResponseDto>

    @POST("/v1/episodes/{episodeId}/dismiss")
    suspend fun dismissEpisode(
        @Header("Authorization") authorization: String,
        @Path("episodeId") episodeId: String
    ): Response<EpisodeDismissResponseDto>
}

internal fun createInterventionsApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): InterventionsApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(InterventionsApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object InterventionsModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideInterventionsApi(): InterventionsApi =
        createInterventionsApi(defaultOrigin, allowTestLoopback = true)
}
