package dev.risecircle.shell

import dev.risecircle.shell.core.push.InboxItem
import dev.risecircle.shell.core.push.InboxResponse
import dev.risecircle.shell.core.push.NotificationPrefItem
import dev.risecircle.shell.core.push.PreferencesResponse
import dev.risecircle.shell.core.push.alertCandidate
import dev.risecircle.shell.core.push.isNewerItem
import dev.risecircle.shell.core.realtime.RealtimeConnectionState
import dev.risecircle.shell.core.realtime.WsHintEvent
import dev.risecircle.shell.feature.today.PendingLogEntry
import dev.risecircle.shell.feature.today.TodayUiState
import dev.risecircle.shell.feature.today.queueChangedWhenIdle
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.take
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FinalIntegrationTest {
    private val id = "11111111-1111-4111-8111-111111111111"
    private val now = "2026-12-23T10:00:00Z"
    private val item = InboxItem(id, "chat", "circle", id, "Update", now, "2026-12-24T00:00:00Z")
    private val choice = NotificationPrefItem("chat", pushEnabled = true, quietHoursEnabled = true)

    private fun alert(
        rows: List<InboxItem>, at: String = now, zone: String = "Asia/Kolkata",
        settings: List<NotificationPrefItem> = listOf(choice)
    ) = alertCandidate(InboxResponse(rows, serverTime = at), PreferencesResponse(settings, at), "chat", zone)

    @Test fun alertUsesRecipientZoneAtCreationAndDelivery() {
        fun at(time: String) = "2026-12-23T${time}:00Z"
        fun check(time: String) = alert(listOf(item.copy(createdAt = at(time))), at(time))
        assertNull(check("02:29"))
        assertEquals(id, check("02:30")?.id)
        assertEquals(id, check("16:29")?.id)
        assertNull(check("16:30"))
        assertNull(alert(listOf(item.copy(createdAt = at("02:29"))), at("02:31")))
        assertNull(alert(listOf(item.copy(createdAt = at("16:29"))), at("16:30")))
        assertNull(alert(listOf(item), zone = "missing-zone"))
        val night = item.copy(createdAt = at("16:31"))
        assertEquals(night, alert(listOf(night), night.createdAt,
            settings = listOf(choice.copy(quietHoursEnabled = false))))
    }

    @Test fun alertRequiresOneFreshAuthorizedUnreadRow() {
        val second = item.copy(id = id.replace('1', '2'))
        assertEquals(item, alert(listOf(item, second.copy(readAt = now))))
        assertNull(alert(listOf(item, second)))
        assertNull(alert(listOf(item.copy(category = "support"))))
        assertNull(alert(listOf(item.copy(expiresAt = now))))
        assertNull(alert(listOf(item.copy(createdAt = "invalid"))))
        assertNull(alert(listOf(item.copy(createdAt = "2026-12-23T10:00:01Z"))))
        assertNull(alert(listOf(item.copy(createdAt = "2026-12-23T09:45:00Z"))))
        assertNull(alert(listOf(item), settings = listOf(choice.copy(pushEnabled = false))))
        assertNull(alert(listOf(item), settings = listOf(choice, choice)))
        assertNull(alert(listOf(item), settings = emptyList()))
    }

    @Test fun alertCursorSuppressesReplaysAndStaleBindings() {
        assertTrue(isNewerItem(item, "2026-12-23T09:59:59Z"))
        assertFalse(isNewerItem(item, now))
        assertFalse(isNewerItem(item, "2026-12-23T10:00:01Z"))
        assertFalse(isNewerItem(item, "invalid"))
    }

    @Test fun pendingDrainWaitsForForegroundWriteAndIgnoresUnchangedQueue() = runBlocking<Unit> {
        val row = PendingLogEntry("id", "sid", "goal", "2026-12-23", 1, 0)
        val state = MutableStateFlow(TodayUiState(loading = true, pending = listOf(row)))
        val drained = async(start = CoroutineStart.UNDISPATCHED) {
            queueChangedWhenIdle(state) { emptyList() }
        }
        assertFalse(drained.isCompleted)
        state.value = state.value.copy(loading = false)
        assertTrue(withTimeout(2000) { drained.await() })
        assertFalse(queueChangedWhenIdle(state) { listOf(row) })
        assertTrue(queueChangedWhenIdle(state) { listOf(row.copy(deniedStatus = 409)) })
        state.value = TodayUiState()
        assertFalse(queueChangedWhenIdle(state) { error("No pending row to reconcile") })
    }

    private fun page(head: Int, next: Int, vararg seq: Int): String {
        val changes = seq.joinToString(",") {
            """{"seq":$it,"event_id":"e$it","kind":"changed","resource_id":"r","payload":{},"created_at":"$now"}"""
        }
        return """{"stream":"circle:c","head_seq":$head,"next_cursor":$next,"snapshot_required":false,"changes":[$changes]}"""
    }

    @Test fun gapIsRepairedInOrderBeforeNextHintAndDuplicatesAreIgnored() = runBlocking<Unit> {
        val fixture = IntegrationFixture()
        fixture.server.start()
        try {
            fixture.signIn()
            val client = fixture.realtime
            fixture.reply(page(0, 0), 200)
            client.subscribe("circle:c")
            fixture.request("GET", "/v1/sync")
            val events = async(start = CoroutineStart.UNDISPATCHED) { client.hints.take(4).toList() }
            fixture.reply(page(3, 2, 1, 2), 200)
            fixture.reply(page(3, 3, 3), 200)
            val gap = WsHintEvent("circle:c", 3, "untrusted", "changed")
            client.receiveHint(gap)
            client.receiveHint(gap)
            client.receiveHint(gap.copy(seq = 4, eventId = "e4"))
            assertEquals(listOf("e1", "e2", "e3", "e4"),
                withTimeout(3000) { events.await() }.map { it.eventId })
            assertTrue(fixture.request("GET", "/v1/sync").path.orEmpty().contains("cursor=0"))
            assertTrue(fixture.request("GET", "/v1/sync").path.orEmpty().contains("cursor=2"))
            client.unsubscribe("circle:c")
            client.receiveHint(gap.copy(seq = 8))
            assertEquals(4, fixture.server.requestCount)
        } finally {
            fixture.server.shutdown()
        }
    }

    @Test fun malformedRepairDoesNotAdvanceCursorAndEachFailureInvalidatesTheProjection() = runBlocking<Unit> {
        val fixture = IntegrationFixture()
        fixture.server.start()
        try {
            fixture.signIn()
            val client = fixture.realtime
            fixture.reply(page(2, 2, 2, 1), 200)
            client.subscribe("circle:c")
            fixture.request("GET", "/v1/sync")
            assertEquals(RealtimeConnectionState.SnapshotRequired, client.connectionState.value)
            assertEquals(1L, client.snapshots.value)
            fixture.reply(page(3, 0), 200)
            client.receiveHint(WsHintEvent("circle:c", 3, "e3", "changed"))
            assertTrue(fixture.request("GET", "/v1/sync").path.orEmpty().contains("cursor=0"))
            assertEquals(2L, client.snapshots.value)
            client.unsubscribe("circle:c")
        } finally {
            fixture.server.shutdown()
        }
    }
}
