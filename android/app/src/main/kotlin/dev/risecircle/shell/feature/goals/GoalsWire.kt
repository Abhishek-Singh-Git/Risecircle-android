package dev.risecircle.shell.feature.goals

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

@Serializable
data class GoalCreateRequestDto(
    val title: String,
    val target: Int,
    val unit: String
)

@Serializable
data class GoalUpdateRequestDto(
    val title: String? = null,
    val target: Int? = null,
    val version: Long
)

@Serializable
data class GoalViewDto(
    val id: String,
    val title: String,
    val target: Int,
    @SerialName("next_day_target") val nextDayTarget: Int? = null,
    val unit: String,
    val version: Long,
    @SerialName("created_local_date") val createdLocalDate: String,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String
)

@Serializable
data class GoalListResponseDto(val items: List<GoalViewDto>)

interface GoalsApi {
    @POST("/v1/goals")
    suspend fun createGoal(
        @Header("Authorization") authorization: String,
        @Body body: GoalCreateRequestDto
    ): Response<GoalViewDto>

    @GET("/v1/goals")
    suspend fun listGoals(
        @Header("Authorization") authorization: String
    ): Response<GoalListResponseDto>

    @GET("/v1/goals/{goalId}")
    suspend fun getGoal(
        @Header("Authorization") authorization: String,
        @Path("goalId") goalId: String
    ): Response<GoalViewDto>

    @PATCH("/v1/goals/{goalId}")
    suspend fun updateGoal(
        @Header("Authorization") authorization: String,
        @Path("goalId") goalId: String,
        @Body body: GoalUpdateRequestDto
    ): Response<GoalViewDto>

    @DELETE("/v1/goals/{goalId}")
    suspend fun deleteGoal(
        @Header("Authorization") authorization: String,
        @Path("goalId") goalId: String
    ): Response<Unit>
}

internal fun createGoalsApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): GoalsApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(GoalsApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object GoalsModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideGoalsApi(): GoalsApi = createGoalsApi(defaultOrigin, allowTestLoopback = true)
}
