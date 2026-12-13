package dev.risecircle.shell.core.network

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class CircleCreateRequest(
    val name: String,
    val capacity: Int,
    val password: String
)

@Serializable
data class CircleView(
    val id: String,
    val name: String,
    val capacity: Int,
    @SerialName("invite_generation") val inviteGeneration: Long,
    @SerialName("leader_id") val leaderId: String,
    val role: String,
    @SerialName("member_count") val memberCount: Int,
    val version: Long,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class CircleListResponse(
    val items: List<CircleView>,
    @SerialName("next_cursor") val nextCursor: String? = null,
    @SerialName("server_time") val serverTime: String
)

@Serializable
data class JoinRequestCreateRequest(
    val name: String,
    val password: String
)

@Serializable
data class JoinRequestView(
    val id: String,
    @SerialName("circle_id") val circleId: String,
    val status: String,
    @SerialName("invite_generation") val inviteGeneration: Long,
    @SerialName("expires_at") val expiresAt: String,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class JoinRequestListResponse(
    val items: List<JoinRequestView>,
    @SerialName("next_cursor") val nextCursor: String? = null,
    @SerialName("server_time") val serverTime: String
)

@Serializable
data class RotateSecretRequest(
    val password: String
)

@Serializable
data class RotateSecretResponse(
    @SerialName("circle_id") val circleId: String,
    @SerialName("invite_generation") val inviteGeneration: Long,
    val version: Long,
    @SerialName("cancelled_requests") val cancelledRequests: Int
)

@Serializable
data class MemberView(
    @SerialName("principal_id") val principalId: String,
    @SerialName("display_name") val displayName: String,
    val role: String,
    @SerialName("joined_at") val joinedAt: String
)

@Serializable
data class MemberListResponse(
    val items: List<MemberView>,
    @SerialName("next_cursor") val nextCursor: String? = null,
    @SerialName("server_time") val serverTime: String
)

@Serializable
data class CircleJoinRequestItem(
    val id: String,
    @SerialName("requester_id") val requesterId: String,
    @SerialName("display_name") val displayName: String,
    val status: String,
    @SerialName("invite_generation") val inviteGeneration: Long,
    @SerialName("expires_at") val expiresAt: String,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class CircleJoinRequestListResponse(
    val items: List<CircleJoinRequestItem>,
    @SerialName("next_cursor") val nextCursor: String? = null,
    @SerialName("server_time") val serverTime: String
)

@Serializable
data class JoinDecisionRequest(
    val decision: String
)

@Serializable
data class JoinDecisionResponse(
    @SerialName("request_id") val requestId: String,
    @SerialName("circle_id") val circleId: String,
    val status: String,
    val version: Long
)

@Serializable
data class RemoveMemberRequest(
    @SerialName("member_id") val memberId: String
)

@Serializable
data class TransferOfferRequest(
    @SerialName("successor_id") val successorId: String
)

@Serializable
data class TransferOfferView(
    val id: String,
    @SerialName("circle_id") val circleId: String,
    @SerialName("from_leader_id") val fromLeaderId: String,
    @SerialName("successor_id") val successorId: String,
    val status: String,
    @SerialName("expires_at") val expiresAt: String,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class TransferListResponse(
    val items: List<TransferOfferView>,
    @SerialName("next_cursor") val nextCursor: String? = null,
    @SerialName("server_time") val serverTime: String
)

@Serializable
data class MembershipMutationResponse(
    @SerialName("circle_id") val circleId: String,
    val status: String,
    val version: Long
)

@Serializable
data class ReportCreateRequest(
    val kind: String,
    @SerialName("target_id") val targetId: String,
    val reason: String
)

@Serializable
data class ReportAcceptedResponse(
    @SerialName("report_id") val reportId: String,
    val status: String,
    @SerialName("escalation_due_at") val escalationDueAt: String
)

@Serializable
data class BlockStateResponse(
    @SerialName("blocked_principal_id") val blockedPrincipalId: String,
    val active: Boolean,
    @SerialName("updated_at") val updatedAt: String
)

@Serializable
data class BlockedPrincipalItem(
    @SerialName("blocked_principal_id") val blockedPrincipalId: String,
    @SerialName("updated_at") val updatedAt: String
)

@Serializable
data class BlockedListResponse(
    val items: List<BlockedPrincipalItem>,
    @SerialName("next_cursor") val nextCursor: String? = null,
    @SerialName("server_time") val serverTime: String
)
