package dev.risecircle.shell

import dev.risecircle.shell.core.network.BlockedListResponse
import dev.risecircle.shell.core.network.CircleListResponse
import dev.risecircle.shell.core.network.CircleView
import dev.risecircle.shell.core.network.JoinDecisionResponse
import dev.risecircle.shell.core.network.MembershipMutationResponse
import dev.risecircle.shell.core.network.ReportAcceptedResponse
import dev.risecircle.shell.core.network.TransferListResponse
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Test

class CirclesWireTest {
    private val json = Json { ignoreUnknownKeys = false }

    @Test
    fun circlesWireMatchesServerContracts() {
        val circlePayload = """
            {
              "items": [{
                "id": "11111111-1111-1111-1111-111111111111",
                "name": "Morning Crew",
                "capacity": 6,
                "invite_generation": 2,
                "leader_id": "22222222-2222-2222-2222-222222222222",
                "role": "leader",
                "member_count": 3,
                "version": 4,
                "created_at": "2026-12-14T00:00:00Z"
              }],
              "next_cursor": null,
              "server_time": "2026-12-14T00:01:00Z"
            }
        """.trimIndent()
        val circles = json.decodeFromString(CircleListResponse.serializer(), circlePayload)
        assertEquals(1, circles.items.size)
        assertEquals("Morning Crew", circles.items[0].name)
        assertEquals(2L, circles.items[0].inviteGeneration)

        val decisionPayload = """
            {
              "request_id": "33333333-3333-3333-3333-333333333333",
              "circle_id": "11111111-1111-1111-1111-111111111111",
              "status": "accepted",
              "version": 5
            }
        """.trimIndent()
        val decision = json.decodeFromString(JoinDecisionResponse.serializer(), decisionPayload)
        assertEquals("accepted", decision.status)

        val transferPayload = """
            {
              "items": [{
                "id": "44444444-4444-4444-4444-444444444444",
                "circle_id": "11111111-1111-1111-1111-111111111111",
                "from_leader_id": "22222222-2222-2222-2222-222222222222",
                "successor_id": "55555555-5555-5555-5555-555555555555",
                "status": "pending",
                "expires_at": "2026-12-21T00:00:00Z",
                "created_at": "2026-12-14T00:00:00Z"
              }],
              "next_cursor": null,
              "server_time": "2026-12-14T00:01:00Z"
            }
        """.trimIndent()
        val transfers = json.decodeFromString(TransferListResponse.serializer(), transferPayload)
        assertEquals("pending", transfers.items[0].status)

        val reportPayload = """
            {
              "report_id": "66666666-6666-6666-6666-666666666666",
              "status": "open",
              "escalation_due_at": "2026-12-15T00:00:00Z"
            }
        """.trimIndent()
        val report = json.decodeFromString(ReportAcceptedResponse.serializer(), reportPayload)
        assertEquals("open", report.status)

        val blocksPayload = """
            {
              "items": [{
                "blocked_principal_id": "77777777-7777-7777-7777-777777777777",
                "updated_at": "2026-12-14T00:00:00Z"
              }],
              "next_cursor": null,
              "server_time": "2026-12-14T00:01:00Z"
            }
        """.trimIndent()
        val blocks = json.decodeFromString(BlockedListResponse.serializer(), blocksPayload)
        assertEquals(1, blocks.items.size)

        val mutationPayload = """
            {
              "circle_id": "11111111-1111-1111-1111-111111111111",
              "status": "disbanded",
              "version": 6
            }
        """.trimIndent()
        val mutation = json.decodeFromString(MembershipMutationResponse.serializer(), mutationPayload)
        assertEquals("disbanded", mutation.status)
    }
}
