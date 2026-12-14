package dev.risecircle.shell.feature.chat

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
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

@Serializable
data class MessageCreateRequestDto(
    val text: String,
    @SerialName("client_uuid") val clientUuid: String
)

@Serializable
data class ReactionPutRequestDto(val kind: String)

@Serializable
data class ReactionCountsDto(
    val heart: Int = 0,
    val clap: Int = 0,
    @SerialName("thumbs_up") val thumbsUp: Int = 0
)

@Serializable
data class MessageAuthorDto(
    val id: String,
    @SerialName("display_name") val displayName: String
)

@Serializable
data class MessageViewDto(
    val id: String,
    @SerialName("circle_id") val circleId: String,
    val sender: MessageAuthorDto,
    val text: String,
    val version: Long,
    val reactions: ReactionCountsDto,
    @SerialName("my_reaction") val myReaction: String? = null,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class MessageListResponseDto(
    val items: List<MessageViewDto>,
    @SerialName("next_cursor") val nextCursor: String? = null
)

@Serializable
data class ReactionSummaryResponseDto(
    @SerialName("message_id") val messageId: String,
    val version: Long,
    val reactions: ReactionCountsDto,
    @SerialName("my_reaction") val myReaction: String? = null
)

interface ChatApi {
    @GET("/v1/circles/{circleId}/messages")
    suspend fun listMessages(
        @Header("Authorization") authorization: String,
        @Path("circleId") circleId: String,
        @Query("limit") limit: Int = 30
    ): Response<MessageListResponseDto>

    @POST("/v1/circles/{circleId}/messages")
    suspend fun sendMessage(
        @Header("Authorization") authorization: String,
        @Path("circleId") circleId: String,
        @Body body: MessageCreateRequestDto
    ): Response<MessageViewDto>

    @DELETE("/v1/messages/{messageId}")
    suspend fun deleteMessage(
        @Header("Authorization") authorization: String,
        @Path("messageId") messageId: String
    ): Response<Unit>

    @PUT("/v1/messages/{messageId}/reaction")
    suspend fun putReaction(
        @Header("Authorization") authorization: String,
        @Path("messageId") messageId: String,
        @Body body: ReactionPutRequestDto
    ): Response<ReactionSummaryResponseDto>

    @DELETE("/v1/messages/{messageId}/reaction")
    suspend fun deleteReaction(
        @Header("Authorization") authorization: String,
        @Path("messageId") messageId: String
    ): Response<ReactionSummaryResponseDto>
}

internal fun createChatApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): ChatApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(ChatApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object ChatModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideChatApi(): ChatApi = createChatApi(defaultOrigin, allowTestLoopback = true)
}
