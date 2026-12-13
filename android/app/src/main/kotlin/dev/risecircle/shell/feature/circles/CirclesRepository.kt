package dev.risecircle.shell.feature.circles

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.CircleCreateRequest
import dev.risecircle.shell.core.network.CircleJoinRequestListResponse
import dev.risecircle.shell.core.network.CircleListResponse
import dev.risecircle.shell.core.network.CircleView
import dev.risecircle.shell.core.network.CirclesApi
import dev.risecircle.shell.core.network.JoinDecisionRequest
import dev.risecircle.shell.core.network.JoinDecisionResponse
import dev.risecircle.shell.core.network.JoinRequestCreateRequest
import dev.risecircle.shell.core.network.JoinRequestListResponse
import dev.risecircle.shell.core.network.JoinRequestView
import dev.risecircle.shell.core.network.MemberListResponse
import dev.risecircle.shell.core.network.MembershipMutationResponse
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.RemoveMemberRequest
import dev.risecircle.shell.core.network.RotateSecretRequest
import dev.risecircle.shell.core.network.RotateSecretResponse
import dev.risecircle.shell.core.network.TransferListResponse
import dev.risecircle.shell.core.network.TransferOfferRequest
import dev.risecircle.shell.core.network.TransferOfferView
import dev.risecircle.shell.core.session.SessionManager
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class CirclesRepository @Inject constructor(
    private val api: CirclesApi,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) {
    suspend fun createCircle(name: String, capacity: Int, secret: String): Outcome<CircleView> =
        withContext(threads.io) {
            val key = UUID.randomUUID().toString()
            sessions.withAuthenticatedCall { token ->
                api.createCircle(
                    "Bearer $token",
                    key,
                    CircleCreateRequest(name.trim(), capacity, secret)
                )
            }
        }

    suspend fun listCircles(): Outcome<CircleListResponse> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.listCircles("Bearer $token") }
    }

    suspend fun getCircle(circleId: String): Outcome<CircleView> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.getCircle("Bearer $token", circleId) }
    }

    suspend fun requestJoin(name: String, secret: String): Outcome<JoinRequestView> =
        withContext(threads.io) {
            val key = UUID.randomUUID().toString()
            sessions.withAuthenticatedCall { token ->
                api.createJoinRequest(
                    "Bearer $token",
                    key,
                    JoinRequestCreateRequest(name.trim(), secret)
                )
            }
        }

    suspend fun listMyJoinRequests(): Outcome<JoinRequestListResponse> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token -> api.listMyJoinRequests("Bearer $token") }
        }

    suspend fun withdrawJoinRequest(requestId: String): Outcome<Unit> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.withdrawJoinRequest("Bearer $token", requestId)
            }
        }

    suspend fun rotateSecret(circleId: String, newSecret: String): Outcome<RotateSecretResponse> =
        withContext(threads.io) {
            val key = UUID.randomUUID().toString()
            sessions.withAuthenticatedCall { token ->
                api.rotateSecret(
                    "Bearer $token",
                    key,
                    circleId,
                    RotateSecretRequest(newSecret)
                )
            }
        }

    suspend fun listMembers(circleId: String): Outcome<MemberListResponse> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token -> api.listMembers("Bearer $token", circleId) }
        }

    suspend fun listCircleRequests(circleId: String): Outcome<CircleJoinRequestListResponse> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.listCircleRequests("Bearer $token", circleId)
            }
        }

    suspend fun decideJoinRequest(
        requestId: String,
        decision: String
    ): Outcome<JoinDecisionResponse> = withContext(threads.io) {
        val key = UUID.randomUUID().toString()
        sessions.withAuthenticatedCall { token ->
            api.decideJoinRequest(
                "Bearer $token",
                key,
                requestId,
                JoinDecisionRequest(decision)
            )
        }
    }

    suspend fun leaveCircle(circleId: String): Outcome<MembershipMutationResponse> =
        withContext(threads.io) {
            val key = UUID.randomUUID().toString()
            sessions.withAuthenticatedCall { token ->
                api.leaveCircle("Bearer $token", key, circleId)
            }
        }

    suspend fun removeMember(
        circleId: String,
        memberId: String
    ): Outcome<MembershipMutationResponse> = withContext(threads.io) {
        val key = UUID.randomUUID().toString()
        sessions.withAuthenticatedCall { token ->
            api.removeMember("Bearer $token", key, circleId, RemoveMemberRequest(memberId))
        }
    }

    suspend fun offerTransfer(
        circleId: String,
        successorId: String
    ): Outcome<TransferOfferView> = withContext(threads.io) {
        val key = UUID.randomUUID().toString()
        sessions.withAuthenticatedCall { token ->
            api.offerTransfer(
                "Bearer $token",
                key,
                circleId,
                TransferOfferRequest(successorId)
            )
        }
    }

    suspend fun acceptTransfer(offerId: String): Outcome<MembershipMutationResponse> =
        withContext(threads.io) {
            val key = UUID.randomUUID().toString()
            sessions.withAuthenticatedCall { token ->
                api.acceptTransfer("Bearer $token", key, offerId)
            }
        }

    suspend fun listMyTransfers(): Outcome<TransferListResponse> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token -> api.listMyTransfers("Bearer $token") }
    }

    suspend fun disbandCircle(circleId: String): Outcome<MembershipMutationResponse> =
        withContext(threads.io) {
            val key = UUID.randomUUID().toString()
            sessions.withAuthenticatedCall { token ->
                api.disbandCircle("Bearer $token", key, circleId)
            }
        }
}
