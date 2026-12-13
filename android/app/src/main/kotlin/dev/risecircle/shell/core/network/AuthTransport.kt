package dev.risecircle.shell.core.network

import okhttp3.HttpUrl
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST

/** Anonymous auth and refresh endpoints. Uses a separate non-recursive Retrofit client. */
interface AuthApi {
    @POST("/v1/auth/register")
    suspend fun register(
        @Header("Idempotency-Key") key: String,
        @Body body: RegisterRequest
    ): Response<AcceptedResponse>

    @POST("/v1/auth/otp/send")
    suspend fun sendOtp(@Body body: OtpSendRequest): Response<AcceptedResponse>

    @POST("/v1/auth/verify")
    suspend fun verifyOtp(@Body body: VerifyOtpRequest): Response<Unit>

    @POST("/v1/auth/login")
    suspend fun login(@Body body: LoginRequest): Response<SessionTokensResponse>

    @POST("/v1/auth/refresh")
    suspend fun refresh(@Body body: RefreshRequest): Response<SessionTokensResponse>

    @POST("/v1/auth/password/request")
    suspend fun requestPasswordReset(@Body body: PasswordResetRequest): Response<AcceptedResponse>

    @POST("/v1/auth/password/verify")
    suspend fun verifyPasswordReset(@Body body: PasswordResetVerifyRequest): Response<ResetGrantResponse>

    @POST("/v1/auth/password/confirm")
    suspend fun confirmPasswordReset(@Body body: PasswordResetConfirmRequest): Response<Unit>
}

/** Authenticated endpoints requiring a verified Bearer token. */
interface ProtectedAuthApi {
    @POST("/v1/auth/logout")
    suspend fun logout(@Header("Authorization") authorization: String): Response<Unit>

    @POST("/v1/auth/logout-all")
    suspend fun logoutAll(@Header("Authorization") authorization: String): Response<Unit>

    @GET("/v1/me")
    suspend fun me(@Header("Authorization") authorization: String): Response<MeProfileResponse>
}

internal fun createAuthApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): AuthApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(AuthApi::class.java)
}

internal fun createProtectedAuthApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): ProtectedAuthApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(ProtectedAuthApi::class.java)
}
