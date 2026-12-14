package dev.risecircle.shell.feature.rankings

import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.network.TestTransportTrust
import dev.risecircle.shell.core.network.Transport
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
import retrofit2.http.Query

@Serializable
data class StandingEntryDto(
    @SerialName("principal_id") val principalId: String,
    val rank: Int,
    val score: Int
)

@Serializable
data class TeamStandingEntryDto(
    @SerialName("roster_id") val rosterId: String,
    @SerialName("team_id") val teamId: String,
    @SerialName("team_name") val teamName: String? = null,
    val rank: Int,
    @SerialName("display_score") val displayScore: Double,
    val numerator: Int,
    val denominator: Int
)

@Serializable
data class RankingsResponseDto(
    @SerialName("circle_id") val circleId: String,
    @SerialName("week_start") val weekStart: String,
    @SerialName("week_key") val weekKey: String,
    val revision: Int,
    val provisional: Boolean,
    val format: String = "individual",
    val entries: List<StandingEntryDto> = emptyList(),
    @SerialName("team_entries") val teamEntries: List<TeamStandingEntryDto> = emptyList()
)

@Serializable
data class WeekSummaryDto(
    @SerialName("week_start") val weekStart: String,
    @SerialName("week_key") val weekKey: String,
    val revision: Int,
    val provisional: Boolean
)

@Serializable
data class WeeksListResponseDto(val weeks: List<WeekSummaryDto>)

@Serializable
data class BadgeGrantDto(
    @SerialName("badge_code") val badgeCode: String,
    @SerialName("granted_at") val grantedAt: String
)

@Serializable
data class ProgressionDto(
    @SerialName("xp_total") val xpTotal: Int,
    @SerialName("verified_win_count") val verifiedWinCount: Int,
    val badges: List<BadgeGrantDto>
)

@Serializable
data class DailyScoreDto(
    @SerialName("circle_id") val circleId: String,
    @SerialName("local_date") val localDate: String,
    @SerialName("win_points") val winPoints: Int,
    @SerialName("usage_available") val usageAvailable: Boolean,
    @SerialName("usage_points") val usagePoints: Int? = null,
    @SerialName("total_points") val totalPoints: Int,
    @SerialName("policy_version") val policyVersion: Int,
    @SerialName("closed_at") val closedAt: String? = null
)

@Serializable
data class TeamInviteDto(
    @SerialName("invite_id") val inviteId: String,
    @SerialName("roster_id") val rosterId: String,
    @SerialName("team_id") val teamId: String,
    @SerialName("circle_id") val circleId: String,
    @SerialName("week_start") val weekStart: String,
    val format: String,
    @SerialName("team_name") val teamName: String? = null,
    @SerialName("inviter_id") val inviterId: String,
    val status: String,
    @SerialName("created_at") val createdAt: String,
    @SerialName("decided_at") val decidedAt: String? = null
)

@Serializable
data class TeamInvitesResponseDto(val invites: List<TeamInviteDto>)

@Serializable
data class TeamInviteDecisionRequestDto(val decision: String)

interface RankingsApi {
    @GET("/v1/circles/{circle_id}/rankings")
    suspend fun getRankings(
        @Header("Authorization") auth: String,
        @Path("circle_id") circleId: String,
        @Query("week") week: String? = null,
        @Query("format") format: String = "individual"
    ): Response<RankingsResponseDto>

    @GET("/v1/circles/{circle_id}/rankings/weeks")
    suspend fun listWeeks(
        @Header("Authorization") auth: String,
        @Path("circle_id") circleId: String
    ): Response<WeeksListResponseDto>

    @GET("/v1/me/progression")
    suspend fun getProgression(
        @Header("Authorization") auth: String
    ): Response<ProgressionDto>

    @GET("/v1/me/scores/{score_date}")
    suspend fun getDailyScore(
        @Header("Authorization") auth: String,
        @Path("score_date") scoreDate: String,
        @Query("circle_id") circleId: String
    ): Response<DailyScoreDto>

    @GET("/v1/me/team-invites")
    suspend fun listTeamInvites(
        @Header("Authorization") auth: String
    ): Response<TeamInvitesResponseDto>

    @POST("/v1/team-invites/{invite_id}/decision")
    suspend fun decideTeamInvite(
        @Header("Authorization") auth: String,
        @Path("invite_id") inviteId: String,
        @Body body: TeamInviteDecisionRequestDto
    ): Response<TeamInviteDto>
}

internal fun createRankingsApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): RankingsApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return Transport.build(origin, testTrust).create(RankingsApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object RankingsModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideRankingsApi(): RankingsApi =
        createRankingsApi(defaultOrigin, allowTestLoopback = true)
}
