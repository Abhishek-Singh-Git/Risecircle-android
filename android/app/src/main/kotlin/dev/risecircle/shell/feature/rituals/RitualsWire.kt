package dev.risecircle.shell.feature.rituals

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
data class RitualMemberDto(
    @SerialName("principal_id") val principalId: String,
    val role: String,
    val status: String
)

@Serializable
data class OccurrenceDto(
    @SerialName("occurrence_id") val occurrenceId: String,
    val seq: Int,
    @SerialName("starts_at") val startsAt: String,
    @SerialName("ends_at") val endsAt: String,
    val status: String,
    @SerialName("checked_in_count") val checkedInCount: Int,
    @SerialName("my_checked_in") val myCheckedIn: Boolean
)

@Serializable
data class RitualDto(
    @SerialName("ritual_id") val ritualId: String,
    @SerialName("circle_id") val circleId: String,
    @SerialName("organizer_id") val organizerId: String,
    val title: String,
    @SerialName("preset_kind") val presetKind: String? = null,
    @SerialName("organizer_zone") val organizerZone: String,
    @SerialName("duration_minutes") val durationMinutes: Int,
    val recurrence: String,
    val status: String,
    val members: List<RitualMemberDto>,
    val occurrences: List<OccurrenceDto>
)

@Serializable
data class RitualsListResponseDto(val rituals: List<RitualDto>)

@Serializable
data class RitualDecisionRequestDto(val decision: String)

@Serializable
data class CheckinDto(
    @SerialName("occurrence_id") val occurrenceId: String,
    @SerialName("ritual_id") val ritualId: String,
    @SerialName("principal_id") val principalId: String,
    @SerialName("checked_in_at") val checkedInAt: String
)

interface RitualsApi {
    @GET("/v1/me/rituals")
    suspend fun listMyRituals(
        @Header("Authorization") auth: String
    ): Response<RitualsListResponseDto>

    @POST("/v1/rituals/{ritual_id}/decision")
    suspend fun decideRitual(
        @Header("Authorization") auth: String,
        @Path("ritual_id") ritualId: String,
        @Body body: RitualDecisionRequestDto
    ): Response<RitualDto>

    @POST("/v1/rituals/{ritual_id}/cancel")
    suspend fun cancelRitual(
        @Header("Authorization") auth: String,
        @Path("ritual_id") ritualId: String
    ): Response<RitualDto>

    @POST("/v1/occurrences/{occurrence_id}/check-in")
    suspend fun checkIn(
        @Header("Authorization") auth: String,
        @Path("occurrence_id") occurrenceId: String
    ): Response<CheckinDto>
}

internal fun createRitualsApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): RitualsApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(RitualsApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object RitualsModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideRitualsApi(): RitualsApi =
        createRitualsApi(defaultOrigin, allowTestLoopback = true)
}
