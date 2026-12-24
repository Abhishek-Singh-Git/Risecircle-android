package dev.risecircle.shell.feature.proof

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
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Streaming

@Serializable
data class UploadIntentRequestDto(
    val kind: String,
    val bytes: Long,
    val sha256: String
)

@Serializable
data class UploadIntentResponseDto(
    @SerialName("intent_id") val intentId: String,
    val url: String,
    @SerialName("required_headers") val requiredHeaders: Map<String, String>,
    @SerialName("expires_at") val expiresAt: String
)

@Serializable
data class UploadConfirmResponseDto(
    @SerialName("intent_id") val intentId: String,
    val state: String
)

@Serializable
data class UploadStatusResponseDto(
    @SerialName("intent_id") val intentId: String,
    @SerialName("attempt_id") val attemptId: String,
    val kind: String,
    val state: String,
    @SerialName("rejection_reason") val rejectionReason: String? = null,
    @SerialName("expires_at") val expiresAt: String,
    @SerialName("asset_id") val assetId: String? = null
)

@Serializable
data class SubmitProofRequestDto(
    @SerialName("asset_id") val assetId: String
)

@Serializable
data class SubmitProofResponseDto(
    @SerialName("submission_id") val submissionId: String,
    @SerialName("attempt_id") val attemptId: String,
    val state: String,
    val version: Int,
    @SerialName("submitted_at") val submittedAt: String,
    @SerialName("review_due_at") val reviewDueAt: String
)

@Serializable
data class ViewGrantResponseDto(
    @SerialName("grant_id") val grantId: String,
    val path: String,
    @SerialName("expires_at") val expiresAt: String
)

interface ProofApi {
    @POST("/v1/attempts/{attemptId}/uploads")
    suspend fun createUploadIntent(
        @Header("Authorization") authorization: String,
        @Path("attemptId") attemptId: String,
        @Body body: UploadIntentRequestDto
    ): Response<UploadIntentResponseDto>

    @POST("/v1/uploads/{intentId}/confirm")
    suspend fun confirmUpload(
        @Header("Authorization") authorization: String,
        @Path("intentId") intentId: String
    ): Response<UploadConfirmResponseDto>

    @GET("/v1/uploads/{intentId}")
    suspend fun getUploadStatus(
        @Header("Authorization") authorization: String,
        @Path("intentId") intentId: String
    ): Response<UploadStatusResponseDto>

    @POST("/v1/attempts/{attemptId}/submit")
    suspend fun submitProof(
        @Header("Authorization") authorization: String,
        @Path("attemptId") attemptId: String,
        @Body body: SubmitProofRequestDto
    ): Response<SubmitProofResponseDto>

    @POST("/v1/attempts/{attemptId}/view-grants")
    suspend fun createViewGrant(
        @Header("Authorization") authorization: String,
        @Path("attemptId") attemptId: String
    ): Response<ViewGrantResponseDto>

    @Streaming
    @GET("/v1/media/view/{opaque}")
    suspend fun fetchOneTimeStream(
        @Header("Authorization") authorization: String,
        @Header("Cache-Control") cacheControl: String = "no-store",
        @Path("opaque") opaque: String
    ): Response<ResponseBody>

    @POST("/v1/views/{grantId}/confirm")
    suspend fun confirmView(
        @Header("Authorization") authorization: String,
        @Path("grantId") grantId: String
    ): Response<Unit>
}

internal fun createProofApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): ProofApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(ProofApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object ProofModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideProofApi(): ProofApi = createProofApi(defaultOrigin, allowTestLoopback = true)
}
