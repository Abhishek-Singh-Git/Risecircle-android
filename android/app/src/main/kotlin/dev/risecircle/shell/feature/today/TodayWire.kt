package dev.risecircle.shell.feature.today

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
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

@Serializable
data class GoalInstanceDto(
    val id: String,
    @SerialName("goal_id") val goalId: String,
    val title: String,
    @SerialName("local_date") val localDate: String,
    @SerialName("target_snapshot") val targetSnapshot: Int,
    val unit: String,
    @SerialName("logged_total") val loggedTotal: Int,
    val kept: Boolean,
    @SerialName("current_streak") val currentStreak: Int = 0,
    @SerialName("projection_version") val projectionVersion: Long = 1
)

@Serializable
data class TodayResponseDto(
    @SerialName("local_date") val localDate: String,
    val instances: List<GoalInstanceDto>
)

@Serializable
data class ActivityLogCreateRequestDto(
    @SerialName("client_uuid") val clientUuid: String,
    val amount: Int,
    val date: String
)

@Serializable
data class ActivityLogPatchRequestDto(
    val amount: Int,
    val version: Long
)

@Serializable
data class ActivityLogViewDto(
    val id: String,
    @SerialName("goal_id") val goalId: String,
    @SerialName("instance_id") val instanceId: String,
    @SerialName("client_uuid") val clientUuid: String,
    @SerialName("local_date") val localDate: String,
    val amount: Int,
    val version: Long,
    @SerialName("logged_at") val loggedAt: String,
    @SerialName("updated_at") val updatedAt: String,
    @SerialName("instance_logged_total") val instanceLoggedTotal: Int,
    @SerialName("instance_kept") val instanceKept: Boolean
)

@Serializable
data class FeedItemDto(
    val id: String,
    @SerialName("goal_id") val goalId: String,
    @SerialName("goal_title") val goalTitle: String,
    val unit: String,
    @SerialName("local_date") val localDate: String,
    val amount: Int,
    val version: Long,
    @SerialName("logged_at") val loggedAt: String
)

@Serializable
data class FeedResponseDto(
    @SerialName("local_date") val localDate: String,
    val items: List<FeedItemDto>,
    @SerialName("next_cursor") val nextCursor: String? = null
)

interface TodayApi {
    @GET("/v1/me/today")
    suspend fun getToday(@Header("Authorization") authorization: String): Response<TodayResponseDto>

    @GET("/v1/me/feed")
    suspend fun getFeed(
        @Header("Authorization") authorization: String,
        @Query("date") date: String? = null,
        @Query("limit") limit: Int = 50
    ): Response<FeedResponseDto>

    @POST("/v1/goals/{goalId}/logs")
    suspend fun createLog(
        @Header("Authorization") authorization: String,
        @Path("goalId") goalId: String,
        @Body body: ActivityLogCreateRequestDto
    ): Response<ActivityLogViewDto>

    @PATCH("/v1/logs/{logId}")
    suspend fun patchLog(
        @Header("Authorization") authorization: String,
        @Path("logId") logId: String,
        @Body body: ActivityLogPatchRequestDto
    ): Response<ActivityLogViewDto>

    @DELETE("/v1/logs/{logId}")
    suspend fun deleteLog(
        @Header("Authorization") authorization: String,
        @Path("logId") logId: String
    ): Response<Unit>
}

internal fun createTodayApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): TodayApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(TodayApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object TodayModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideTodayApi(): TodayApi = createTodayApi(defaultOrigin, allowTestLoopback = true)
}
