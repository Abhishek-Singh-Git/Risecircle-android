package dev.risecircle.shell.feature.support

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
data class NudgeCreateDto(
    val message: String,
    val version: Int,
    @SerialName("effect_id") val effectId: String? = null
)

@Serializable
data class NudgeSendResponseDto(
    @SerialName("action_id") val actionId: String,
    @SerialName("effect_id") val effectId: String,
    @SerialName("contract_id") val contractId: String,
    @SerialName("remaining_sender_daily") val remainingSenderDaily: Int,
    @SerialName("remaining_target_daily") val remainingTargetDaily: Int,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class SupportActionDto(
    @SerialName("action_id") val actionId: String,
    @SerialName("effect_id") val effectId: String,
    val kind: String,
    @SerialName("circle_id") val circleId: String,
    @SerialName("contract_id") val contractId: String? = null,
    @SerialName("sender_id") val senderId: String? = null,
    @SerialName("target_id") val targetId: String,
    val message: String,
    @SerialName("local_date") val localDate: String,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class SupportListResponseDto(
    val actions: List<SupportActionDto>,
    @SerialName("remaining_nudge_receive_today") val remainingNudgeReceiveToday: Int,
    @SerialName("remaining_nudge_send_today") val remainingNudgeSendToday: Int
)

interface SupportApi {
    @POST("/v1/contracts/{contractId}/nudges")
    suspend fun sendNudge(
        @Header("Authorization") authorization: String,
        @Path("contractId") contractId: String,
        @Body body: NudgeCreateDto
    ): Response<NudgeSendResponseDto>

    @GET("/v1/me/support")
    suspend fun listSupport(
        @Header("Authorization") authorization: String
    ): Response<SupportListResponseDto>
}

internal fun createSupportApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): SupportApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(SupportApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object SupportModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideSupportApi(): SupportApi =
        createSupportApi(defaultOrigin, allowTestLoopback = true)
}
