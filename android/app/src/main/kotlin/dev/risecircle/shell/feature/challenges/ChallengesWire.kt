package dev.risecircle.shell.feature.challenges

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
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.Path

@Serializable
data class LogRuleSpecDto(
    @SerialName("required_unit") val requiredUnit: String,
    @SerialName("target_amount") val targetAmount: Int
)

@Serializable
data class ChallengeCreateRequestDto(
    val conditions: String,
    val stakes: String? = null,
    val deadline: String,
    @SerialName("participant_ids") val participantIds: List<String>,
    val mode: String,
    @SerialName("log_rule") val logRule: LogRuleSpecDto? = null
)

@Serializable
data class AttemptDecisionRequestDto(
    val choice: String,
    @SerialName("goal_id") val goalId: String? = null
)

@Serializable
data class AttemptViewDto(
    @SerialName("attempt_id") val attemptId: String,
    @SerialName("challenge_id") val challengeId: String,
    @SerialName("circle_id") val circleId: String,
    @SerialName("participant_id") val participantId: String,
    @SerialName("reviewer_id") val reviewerId: String,
    val mode: String,
    val state: String,
    val version: Int,
    val conditions: String,
    val stakes: String? = null,
    val deadline: String,
    @SerialName("decided_at") val decidedAt: String? = null,
    @SerialName("bound_goal_id") val boundGoalId: String? = null,
    @SerialName("required_unit") val requiredUnit: String? = null,
    @SerialName("target_amount") val targetAmount: Int? = null
)

@Serializable
data class ChallengeViewDto(
    @SerialName("challenge_id") val challengeId: String,
    @SerialName("circle_id") val circleId: String,
    @SerialName("creator_id") val creatorId: String,
    val conditions: String,
    val stakes: String? = null,
    val deadline: String,
    val mode: String,
    val attempts: List<AttemptViewDto>
)

@Serializable
data class ChallengeListResponseDto(
    val challenges: List<ChallengeViewDto>
)

interface ChallengesApi {
    @POST("/v1/circles/{circleId}/challenges")
    suspend fun createChallenge(
        @Header("Authorization") authorization: String,
        @Path("circleId") circleId: String,
        @Body body: ChallengeCreateRequestDto
    ): Response<ChallengeViewDto>

    @GET("/v1/me/challenges")
    suspend fun listMyChallenges(
        @Header("Authorization") authorization: String
    ): Response<ChallengeListResponseDto>

    @GET("/v1/attempts/{attemptId}")
    suspend fun getAttempt(
        @Header("Authorization") authorization: String,
        @Path("attemptId") attemptId: String
    ): Response<AttemptViewDto>

    @POST("/v1/attempts/{attemptId}/decision")
    suspend fun decideAttempt(
        @Header("Authorization") authorization: String,
        @Path("attemptId") attemptId: String,
        @Body body: AttemptDecisionRequestDto
    ): Response<AttemptViewDto>
}

internal fun createChallengesApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): ChallengesApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(ChallengesApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object ChallengesModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideChallengesApi(): ChallengesApi =
        createChallengesApi(defaultOrigin, allowTestLoopback = true)
}
