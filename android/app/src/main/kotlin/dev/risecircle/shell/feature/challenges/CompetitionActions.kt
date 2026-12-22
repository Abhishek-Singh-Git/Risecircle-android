package dev.risecircle.shell.feature.challenges

import dev.risecircle.shell.core.network.appOrigin
import dev.risecircle.shell.core.network.originRetrofit
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.feature.rituals.RitualDto
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.Path

@Serializable
internal data class ReviewVote(val verdict: String, @SerialName("expected_version") val version: Int)

@Serializable
internal data class ReviewResult(@SerialName("attempt_id") val id: String, val outcome: String)

@Serializable
internal data class TeamProposal(
    val format: String, val week: String, @SerialName("member_ids") val members: List<String>,
    val name: String? = null
)

@Serializable
internal data class TeamReceipt(@SerialName("roster_id") val id: String, val status: String)

@Serializable
internal data class RitualProposal(
    val title: String, @SerialName("member_ids") val members: List<String>,
    @SerialName("organizer_zone") val zone: String, @SerialName("starts_at_local") val start: String,
    @SerialName("duration_minutes") val duration: Int, val recurrence: String,
    @SerialName("occurrence_count") val count: Int
)

internal interface CompetitionApi {
    @GET("/v1/me/challenges?view=history")
    suspend fun archive(@Header("Authorization") auth: String): Response<ChallengeListResponseDto>

    @POST("/v1/attempts/{id}/review")
    suspend fun review(@Header("Authorization") auth: String, @Path("id") id: String,
        @Body vote: ReviewVote): Response<ReviewResult>

    @POST("/v1/circles/{id}/teams")
    suspend fun team(@Header("Authorization") auth: String, @Path("id") id: String,
        @Body proposal: TeamProposal): Response<TeamReceipt>

    @POST("/v1/circles/{id}/rituals")
    suspend fun ritual(@Header("Authorization") auth: String, @Path("id") id: String,
        @Body proposal: RitualProposal): Response<RitualDto>
}

@Singleton
internal class CompetitionActions(
    private val sessions: SessionManager, private val api: CompetitionApi
) {
    @Inject constructor(sessions: SessionManager) :
        this(sessions, originRetrofit(appOrigin, false).create(CompetitionApi::class.java))

    suspend fun archive() = sessions.withAuthenticatedCall { api.archive("Bearer $it") }
    suspend fun review(id: String, vote: ReviewVote) =
        sessions.withAuthenticatedCall { api.review("Bearer $it", id, vote) }
    suspend fun team(id: String, proposal: TeamProposal) =
        sessions.withAuthenticatedCall { api.team("Bearer $it", id, proposal) }
    suspend fun ritual(id: String, proposal: RitualProposal) =
        sessions.withAuthenticatedCall { api.ritual("Bearer $it", id, proposal) }

    // Navigation hint only. Always GET and match the attempt again before showing statements.
    private val cases = mutableMapOf<String, String>()
    private var owner: String? = null
    fun caseFor(attempt: String, discovered: String? = null): String? {
        val session = (sessions.state.value as? SessionState.Authenticated)?.sessionId
        if (session != owner) { cases.clear(); owner = session }
        if (session == null) return null
        if (discovered != null) cases[attempt] = discovered
        return cases[attempt]
    }
}
