package dev.risecircle.shell.core.network

import okhttp3.HttpUrl
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

/** Authenticated /v1 circle & membership endpoints. */
interface CirclesApi {
    @POST("/v1/circles")
    suspend fun createCircle(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Body body: CircleCreateRequest
    ): Response<CircleView>

    @GET("/v1/circles")
    suspend fun listCircles(@Header("Authorization") authorization: String): Response<CircleListResponse>

    @GET("/v1/circles/{circleId}")
    suspend fun getCircle(
        @Header("Authorization") authorization: String,
        @Path("circleId") circleId: String
    ): Response<CircleView>

    @POST("/v1/join-requests")
    suspend fun createJoinRequest(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Body body: JoinRequestCreateRequest
    ): Response<JoinRequestView>

    @GET("/v1/me/join-requests")
    suspend fun listMyJoinRequests(
        @Header("Authorization") authorization: String
    ): Response<JoinRequestListResponse>

    @DELETE("/v1/join-requests/{requestId}")
    suspend fun withdrawJoinRequest(
        @Header("Authorization") authorization: String,
        @Path("requestId") requestId: String
    ): Response<Unit>

    @POST("/v1/circles/{circleId}/rotate-secret")
    suspend fun rotateSecret(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Path("circleId") circleId: String,
        @Body body: RotateSecretRequest
    ): Response<RotateSecretResponse>

    @GET("/v1/circles/{circleId}/members")
    suspend fun listMembers(
        @Header("Authorization") authorization: String,
        @Path("circleId") circleId: String
    ): Response<MemberListResponse>

    @GET("/v1/circles/{circleId}/requests")
    suspend fun listCircleRequests(
        @Header("Authorization") authorization: String,
        @Path("circleId") circleId: String
    ): Response<CircleJoinRequestListResponse>

    @POST("/v1/join-requests/{requestId}/decision")
    suspend fun decideJoinRequest(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Path("requestId") requestId: String,
        @Body body: JoinDecisionRequest
    ): Response<JoinDecisionResponse>

    @POST("/v1/circles/{circleId}/leave")
    suspend fun leaveCircle(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Path("circleId") circleId: String
    ): Response<MembershipMutationResponse>

    @POST("/v1/circles/{circleId}/remove")
    suspend fun removeMember(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Path("circleId") circleId: String,
        @Body body: RemoveMemberRequest
    ): Response<MembershipMutationResponse>

    @POST("/v1/circles/{circleId}/transfer")
    suspend fun offerTransfer(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Path("circleId") circleId: String,
        @Body body: TransferOfferRequest
    ): Response<TransferOfferView>

    @POST("/v1/transfers/{offerId}/accept")
    suspend fun acceptTransfer(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Path("offerId") offerId: String
    ): Response<MembershipMutationResponse>

    @GET("/v1/me/transfers")
    suspend fun listMyTransfers(
        @Header("Authorization") authorization: String
    ): Response<TransferListResponse>

    @POST("/v1/circles/{circleId}/disband")
    suspend fun disbandCircle(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Path("circleId") circleId: String
    ): Response<MembershipMutationResponse>
}

/** Authenticated /v1 safety reporting and person-blocking endpoints. */
interface SafetyApi {
    @POST("/v1/reports")
    suspend fun createReport(
        @Header("Authorization") authorization: String,
        @Header("Idempotency-Key") key: String,
        @Body body: ReportCreateRequest
    ): Response<ReportAcceptedResponse>

    @PUT("/v1/blocks/{principal}")
    suspend fun putBlock(
        @Header("Authorization") authorization: String,
        @Path("principal") principal: String
    ): Response<BlockStateResponse>

    @DELETE("/v1/blocks/{principal}")
    suspend fun deleteBlock(
        @Header("Authorization") authorization: String,
        @Path("principal") principal: String
    ): Response<Unit>

    @GET("/v1/blocks")
    suspend fun listBlocks(
        @Header("Authorization") authorization: String,
        @Query("limit") limit: Int = 20
    ): Response<BlockedListResponse>
}

internal fun createCirclesApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): CirclesApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(CirclesApi::class.java)
}

internal fun createSafetyApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): SafetyApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(SafetyApi::class.java)
}
