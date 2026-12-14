package dev.risecircle.shell.feature.consent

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
import retrofit2.http.PUT
import retrofit2.http.Path

@Serializable
data class TimeoutConditionsDto(
    @SerialName("app_package") val appPackage: String,
    @SerialName("max_minutes") val maxMinutes: Int,
    @SerialName("daily_cap") val dailyCap: Int
)

@Serializable
data class ContractCreateRequestDto(
    @SerialName("helper_id") val helperId: String,
    val scopes: List<String>,
    val conditions: TimeoutConditionsDto? = null,
    @SerialName("expires_at") val expiresAt: String
)

@Serializable
data class ContractDecisionRequestDto(val version: Long)

@Serializable
data class ContractReplaceRequestDto(
    val version: Long,
    val scopes: List<String>,
    val conditions: TimeoutConditionsDto? = null,
    @SerialName("expires_at") val expiresAt: String
)

@Serializable
data class ContractViewDto(
    val id: String,
    @SerialName("circle_id") val circleId: String,
    @SerialName("doer_id") val doerId: String,
    @SerialName("helper_id") val helperId: String,
    val version: Long,
    val state: String,
    val scopes: Map<String, Boolean>,
    val conditions: TimeoutConditionsDto? = null,
    @SerialName("expires_at") val expiresAt: String,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String
)

@Serializable
data class ContractListResponseDto(val items: List<ContractViewDto>)

@Serializable
data class HiddenAppsPutRequestDto(val packages: List<String>)

@Serializable
data class HiddenAppsResponseDto(val packages: List<String>)

interface ConsentApi {
    @POST("/v1/circles/{circleId}/contracts")
    suspend fun offerContract(
        @Header("Authorization") authorization: String,
        @Path("circleId") circleId: String,
        @Body body: ContractCreateRequestDto
    ): Response<ContractViewDto>

    @GET("/v1/me/contracts")
    suspend fun listContracts(
        @Header("Authorization") authorization: String
    ): Response<ContractListResponseDto>

    @POST("/v1/contracts/{contractId}/accept")
    suspend fun acceptContract(
        @Header("Authorization") authorization: String,
        @Path("contractId") contractId: String,
        @Body body: ContractDecisionRequestDto
    ): Response<ContractViewDto>

    @POST("/v1/contracts/{contractId}/decline")
    suspend fun declineContract(
        @Header("Authorization") authorization: String,
        @Path("contractId") contractId: String,
        @Body body: ContractDecisionRequestDto
    ): Response<ContractViewDto>

    @POST("/v1/contracts/{contractId}/revoke")
    suspend fun revokeContract(
        @Header("Authorization") authorization: String,
        @Path("contractId") contractId: String
    ): Response<ContractViewDto>

    @POST("/v1/contracts/{contractId}/replace")
    suspend fun replaceContract(
        @Header("Authorization") authorization: String,
        @Path("contractId") contractId: String,
        @Body body: ContractReplaceRequestDto
    ): Response<ContractViewDto>

    @PUT("/v1/me/hidden-apps")
    suspend fun putHiddenApps(
        @Header("Authorization") authorization: String,
        @Body body: HiddenAppsPutRequestDto
    ): Response<HiddenAppsResponseDto>
}

internal fun createConsentApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): ConsentApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(ConsentApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object ConsentModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideConsentApi(): ConsentApi = createConsentApi(defaultOrigin, allowTestLoopback = true)
}
