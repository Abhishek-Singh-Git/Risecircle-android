package dev.risecircle.shell.feature.support

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import retrofit2.http.Body
import retrofit2.http.GET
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
        @Path("contractId") contractId: String,
        @Body body: NudgeCreateDto
    ): NudgeSendResponseDto

    @GET("/v1/me/support")
    suspend fun listSupport(): SupportListResponseDto
}
