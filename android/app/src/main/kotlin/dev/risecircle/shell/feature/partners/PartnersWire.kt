package dev.risecircle.shell.feature.partners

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
import retrofit2.http.PUT

@Serializable
data class AvailabilityPutRequestDto(
    @SerialName("circle_id") val circleId: String,
    val date: String,
    val available: Boolean
)

@Serializable
data class AvailabilityResponseDto(
    @SerialName("circle_id") val circleId: String,
    @SerialName("local_date") val localDate: String,
    val available: Boolean
)

@Serializable
data class PartnerAssignmentViewDto(
    val id: String,
    @SerialName("circle_id") val circleId: String,
    @SerialName("doer_id") val doerId: String,
    @SerialName("helper_id") val helperId: String,
    @SerialName("local_date") val localDate: String,
    @SerialName("contract_id") val contractId: String,
    @SerialName("contract_version") val contractVersion: Long,
    val state: String,
    @SerialName("expires_at") val expiresAt: String
)

@Serializable
data class AssignmentListResponseDto(val items: List<PartnerAssignmentViewDto>)

interface PartnersApi {
    @PUT("/v1/me/availability")
    suspend fun putAvailability(
        @Header("Authorization") authorization: String,
        @Body body: AvailabilityPutRequestDto
    ): Response<AvailabilityResponseDto>

    @GET("/v1/me/assignments")
    suspend fun listAssignments(
        @Header("Authorization") authorization: String
    ): Response<AssignmentListResponseDto>
}

internal fun createPartnersApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): PartnersApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(PartnersApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object PartnersModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun providePartnersApi(): PartnersApi = createPartnersApi(defaultOrigin, allowTestLoopback = true)
}
