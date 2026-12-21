package dev.risecircle.shell.feature.profile.deletion

import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.network.TestTransportTrust
import dev.risecircle.shell.core.network.originRetrofit
import dev.risecircle.shell.core.push.PushRepository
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

@Serializable
data class OwnedCircleBlockerDto(
    @SerialName("circle_id") val circleId: String,
    val name: String,
    @SerialName("member_count") val memberCount: Int
)

@Serializable
data class DeletionImpactDto(
    @SerialName("can_delete") val canDelete: Boolean,
    @SerialName("owned_circles") val ownedCircles: List<OwnedCircleBlockerDto>
)

@Serializable
data class DeletionRequestDto(
    val password: String
)

@Serializable
data class DeletionReceiptDto(
    @SerialName("request_id") val requestId: String,
    @SerialName("receipt_token") val receiptToken: String? = null,
    val status: String,
    @SerialName("completed_at") val completedAt: String? = null,
    @SerialName("expires_at") val expiresAt: String
)

/** Matches backend /v1/me/deletion-impact, /v1/me/deletion, and header /v1/erasure-status. */
interface DeletionApi {
    @GET("/v1/me/deletion-impact")
    suspend fun getDeletionImpact(
        @Header("Authorization") authorization: String
    ): Response<DeletionImpactDto>

    @POST("/v1/me/deletion")
    suspend fun requestDeletion(
        @Header("Authorization") authorization: String,
        @Body body: DeletionRequestDto
    ): Response<DeletionReceiptDto>

    @GET("/v1/erasure-status")
    suspend fun getErasureStatus(
        @Header("X-Erasure-Receipt") receiptToken: String
    ): Response<DeletionReceiptDto>
}

interface PushStateCleaner {
    suspend fun clearPushState()
}

internal fun createDeletionApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): DeletionApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(DeletionApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object DeletionModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideDeletionApi(): DeletionApi =
        createDeletionApi(defaultOrigin, allowTestLoopback = true)

    @Provides
    @Singleton
    fun providePushStateCleaner(pushRepository: PushRepository): PushStateCleaner =
        object : PushStateCleaner {
            override suspend fun clearPushState() {
                pushRepository.clearLocalPushState()
            }
        }
}
