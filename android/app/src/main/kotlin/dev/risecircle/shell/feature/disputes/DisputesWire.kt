package dev.risecircle.shell.feature.disputes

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
data class DisputeOpenRequestDto(val statement: String)

@Serializable
data class DisputeStatementRequestDto(val statement: String)

@Serializable
data class DisputeStatementViewDto(
    @SerialName("party_id") val partyId: String,
    val role: String,
    val body: String,
    @SerialName("updated_at") val updatedAt: String
)

@Serializable
data class DisputeViewDto(
    @SerialName("case_id") val caseId: String,
    @SerialName("attempt_id") val attemptId: String,
    @SerialName("initial_outcome") val initialOutcome: String,
    val status: String,
    val provisional: Boolean,
    val version: Int,
    @SerialName("statement_due_at") val statementDueAt: String,
    @SerialName("review_target_at") val reviewTargetAt: String,
    @SerialName("opened_at") val openedAt: String,
    @SerialName("closed_at") val closedAt: String? = null,
    @SerialName("resulting_outcome") val resultingOutcome: String? = null,
    @SerialName("decision_rationale") val decisionRationale: String? = null,
    val statements: List<DisputeStatementViewDto>
)

interface DisputesApi {
    @POST("/v1/attempts/{attemptId}/disputes")
    suspend fun openDispute(
        @Header("Authorization") authorization: String,
        @Path("attemptId") attemptId: String,
        @Body body: DisputeOpenRequestDto
    ): Response<DisputeViewDto>

    @GET("/v1/attempts/{attemptId}/disputes")
    suspend fun findByAttempt(
        @Header("Authorization") authorization: String,
        @Path("attemptId") attemptId: String
    ): Response<DisputeViewDto>

    @GET("/v1/disputes/{caseId}")
    suspend fun getDispute(
        @Header("Authorization") authorization: String,
        @Path("caseId") caseId: String
    ): Response<DisputeViewDto>

    @PUT("/v1/disputes/{caseId}/statement")
    suspend fun putStatement(
        @Header("Authorization") authorization: String,
        @Path("caseId") caseId: String,
        @Body body: DisputeStatementRequestDto
    ): Response<DisputeViewDto>
}

internal fun createDisputesApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): DisputesApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(DisputesApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object DisputesModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideDisputesApi(): DisputesApi = createDisputesApi(defaultOrigin, allowTestLoopback = true)
}
