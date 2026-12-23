package dev.risecircle.shell

import androidx.lifecycle.viewModelScope
import dev.risecircle.shell.core.realtime.WsHintEvent
import dev.risecircle.shell.core.session.LogoutResult
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.feature.chat.ChatViewModel
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class IntegrationLifecycleTest {
    private val f = IntegrationFixture()

    @Before fun start() {
        f.server.start()
        Dispatchers.setMain(Dispatchers.Default)
    }

    @After fun stop() {
        Dispatchers.resetMain()
        f.server.shutdown()
    }

    @Test fun coldStartRotatesOnceAndValidatesProfile() = runBlocking<Unit> {
        f.vault.saveRefreshToken("old")
        val sessions = f.manager()
        assertEquals(SessionState.Restoring, sessions.state.value)
        f.reply("""{"access_token":"fresh","refresh_token":"new","expires_in":600,"session_id":"sid"}""", 200)
        f.reply(f.profile, 200)
        listOf(async { sessions.restoreSession() }, async { sessions.restoreSession() }).awaitAll()
        sessions.restoreSession()
        f.request("POST", "/v1/auth/refresh", null)
        f.request("GET", "/v1/me", "Bearer fresh")
        assertEquals(2, f.server.requestCount)
        assertEquals("new", f.vault.readRefreshToken())
        assertEquals("sid", (sessions.state.value as SessionState.Authenticated).sessionId)
    }

    @Test fun absentOrRejectedRefreshEndsSignedOut() = runBlocking<Unit> {
        f.sessions.restoreSession()
        assertTrue(f.sessions.state.value is SessionState.SignedOut)
        assertEquals(0, f.server.requestCount)
        f.vault.saveRefreshToken("stale")
        val restarted = f.manager()
        f.reply(status = 401)
        restarted.restoreSession()
        f.request("POST", "/v1/auth/refresh", null)
        assertTrue(restarted.state.value is SessionState.SignedOut)
        assertNull(f.vault.readRefreshToken())
        assertTrue(f.purgedSessions.isEmpty())
    }

    @Test fun authenticatedRefreshFailureDoesNotDiscardOfflineActivity() = runBlocking<Unit> {
        f.signIn()
        f.reply(status = 401)
        f.reply(status = 401)
        f.chat.listMessages("c")
        f.request("GET", "/v1/circles/c/messages")
        f.request("POST", "/v1/auth/refresh", null)
        assertTrue(f.sessions.state.value is SessionState.SignedOut)
        assertTrue(f.purgedSessions.isEmpty())
    }

    @Test fun reconnectUsesOriginalScopeAndClearsPendingOnConfirmation() = runBlocking<Unit> {
        f.signIn()
        f.reply(status = 503)
        f.sessions.logout(allDevices = true)
        assertEquals(listOf("sid"), f.purgedSessions)
        f.request("POST", "/v1/auth/logout-all")
        val attempt = checkNotNull(f.scheduled.single())
        assertNull(f.vault.readRefreshToken())
        assertTrue(f.vault.isPendingRemoteLogout())
        assertEquals(LogoutResult.OBSOLETE, f.sessions.retryLogout("other"))
        f.reply(status = 503)
        assertEquals(LogoutResult.RETRY, f.sessions.retryLogout(attempt))
        f.request("POST", "/v1/auth/logout-all")
        f.server.enqueue(MockResponse().setResponseCode(204))
        assertEquals(LogoutResult.CONFIRMED, f.sessions.retryLogout(attempt))
        assertEquals(listOf("sid"), f.purgedSessions)
        f.request("POST", "/v1/auth/logout-all")
        assertFalse(f.vault.isPendingRemoteLogout())
        assertFalse((f.sessions.state.value as SessionState.SignedOut).pendingRemoteLogout)
    }

    @Test fun processLossAndNewLoginNeverRevokeTheNewAccount() = runBlocking<Unit> {
        f.signIn()
        f.reply(status = 503)
        f.sessions.logout(allDevices = false)
        f.request("POST", "/v1/auth/logout")
        val attempt = checkNotNull(f.scheduled.single())
        val restarted = f.manager()
        restarted.restoreSession()
        assertTrue((restarted.state.value as SessionState.SignedOut).pendingRemoteLogout)
        assertEquals(LogoutResult.UNCONFIRMED, restarted.retryLogout(attempt))
        f.signIn("different")
        assertNull(f.scheduled.last())
        assertFalse(f.vault.isPendingRemoteLogout())
        assertEquals(LogoutResult.OBSOLETE, f.sessions.retryLogout(attempt))
        assertTrue(f.sessions.state.value is SessionState.Authenticated)
        assertEquals(3, f.server.requestCount)
    }

    @Test fun deniedRemoteLogoutIsNeverReportedAsConfirmed() = runBlocking<Unit> {
        f.signIn()
        f.reply(status = 401)
        f.sessions.logout(allDevices = false)
        f.request("POST", "/v1/auth/logout")
        assertTrue(f.vault.isPendingRemoteLogout())
        assertTrue((f.sessions.state.value as SessionState.SignedOut).pendingRemoteLogout)
        assertNull(f.scheduled.last())
    }

    private fun emptySync(stream: String) =
        """{"stream":"$stream","head_seq":0,"snapshot_required":false,"changes":[],"next_cursor":0}"""

    private fun message(circle: String, id: String) =
        """{"id":"$id","circle_id":"$circle","sender":{"id":"u","display_name":"User"},"text":"hello","version":1,"reactions":{},"created_at":"2026-12-21T00:00:00Z"}"""

    @Test fun lateRefreshCannotReplaceNewCircleAndDenialClearsContent() = runBlocking<Unit> {
        f.signIn()
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        val a = AtomicInteger()
        val b = AtomicInteger()
        f.server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val path = request.path?.substringBefore('?')
                if (path == "/v1/sync") {
                    val stream = checkNotNull(request.requestUrl?.queryParameter("stream"))
                    return MockResponse().setBody(emptySync(stream))
                }
                val circle = when (path) {
                    "/v1/circles/a/messages" -> {
                        if (a.incrementAndGet() == 2) {
                            entered.countDown()
                            if (!release.await(10, TimeUnit.SECONDS)) return MockResponse().setResponseCode(500)
                        }
                        "a"
                    }
                    "/v1/circles/b/messages" -> {
                        if (b.incrementAndGet() > 1) return MockResponse().setResponseCode(403)
                        "b"
                    }
                    else -> return MockResponse().setResponseCode(403)
                }
                val row = message(circle, circle)
                return MockResponse().setBody("""{"items":[$row]}""")
            }
        }
        val vm = ChatViewModel(f.chat, f.realtime, f.threads)
        try {
            vm.openCircle("a")
            withTimeout(7000) { vm.uiState.first { it.messages.singleOrNull()?.id == "a" } }
            val delayed = async(Dispatchers.IO) { vm.refresh("a") }
            assertTrue(entered.await(5, TimeUnit.SECONDS))
            vm.openCircle("b")
            assertTrue(vm.uiState.value.messages.none { it.circleId == "a" })
            withTimeout(7000) { vm.uiState.first { it.messages.singleOrNull()?.id == "b" } }
            assertFalse(f.realtime.isSubscribed("circle:a"))
            assertTrue(f.realtime.isSubscribed("circle:b"))
            release.countDown()
            delayed.await()
            assertEquals("b", vm.uiState.value.messages.single().id)
            vm.refresh("b")
            assertTrue(vm.uiState.value.messages.isEmpty())
            assertTrue(vm.uiState.value.pending.isEmpty())
            assertTrue(vm.uiState.value.error != null)
            assertEquals(2, a.get())
            assertEquals(2, b.get())
        } finally {
            release.countDown()
            vm.viewModelScope.cancel()
        }
    }

    @Test fun lateDenialFromPreviousJoinCannotClearNewSubscription() = runBlocking<Unit> {
        f.signIn()
        val client = f.realtime
        val waiting = CountDownLatch(1)
        val release = CountDownLatch(1)
        val reads = AtomicInteger()
        f.server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (reads.incrementAndGet() == 1) {
                    waiting.countDown()
                    if (!release.await(10, TimeUnit.SECONDS)) return MockResponse().setResponseCode(500)
                    return MockResponse().setResponseCode(403)
                }
                return MockResponse().setBody(emptySync("circle:c"))
            }
        }
        try {
            val first = async(Dispatchers.IO) { client.subscribe("circle:c") }
            assertTrue(waiting.await(5, TimeUnit.SECONDS))
            client.unsubscribe("circle:c")
            val newJoin = async(Dispatchers.IO) { client.subscribe("circle:c") }
            withTimeout(5000) {
                while (!client.isSubscribed("circle:c")) delay(10)
            }
            release.countDown()
            first.await()
            newJoin.await()
            assertEquals(0L, client.accessLoss.value)
            assertTrue(client.isSubscribed("circle:c"))
            assertEquals(2, reads.get())
        } finally {
            release.countDown()
            client.unsubscribe("circle:c")
        }
    }

    @Test fun repairDenialClearsAlreadyVisibleChatAndStopsListening() = runBlocking<Unit> {
        f.signIn()
        val vm = ChatViewModel(f.chat, f.realtime, f.threads)
        try {
            f.reply(emptySync("circle:c"), 200)
            val row = message("c", "visible")
            f.reply("""{"items":[$row]}""", 200)
            vm.openCircle("c")
            withTimeout(7000) { vm.uiState.first { it.messages.size == 1 } }
            f.request("GET", "/v1/sync")
            assertTrue(f.request("GET", "/v1/circles/c/messages").path.orEmpty().contains("limit=50"))
            f.reply(status = 403)
            f.realtime.receiveHint(WsHintEvent("circle:c", 3L, "gap", "chat.message.created"))
            f.request("GET", "/v1/sync")
            val denied = withTimeout(7000) { vm.uiState.first { it.error != null } }
            assertTrue(denied.messages.isEmpty())
            assertTrue(denied.pending.isEmpty())
            assertFalse(f.realtime.isSubscribed("circle:c"))
            assertFalse(vm.editor.value.authorized)
        } finally {
            vm.viewModelScope.cancel()
        }
    }

    @Test fun initialSyncDenialDoesNotFetchMessages() = runBlocking<Unit> {
        f.signIn()
        val vm = ChatViewModel(f.chat, f.realtime, f.threads)
        try {
            f.reply(status = 403)
            vm.openCircle("c")
            withTimeout(7000) { vm.uiState.first { it.error != null } }
            f.request("GET", "/v1/sync")
            assertFalse(f.realtime.isSubscribed("circle:c"))
            assertTrue(vm.uiState.value.messages.isEmpty())
            assertEquals(2, f.server.requestCount)
        } finally {
            vm.viewModelScope.cancel()
        }
    }

    @Test fun uncertainSendReusesUuidAndRejectsDoubleTap() = runBlocking<Unit> {
        f.signIn()
        val vm = ChatViewModel(f.chat, f.realtime, f.threads)
        try {
            f.reply(emptySync("circle:c"), 200)
            f.reply("""{"items":[]}""", 200)
            vm.openCircle("c")
            withTimeout(7000) { vm.uiState.first { it.circleId == "c" && !it.loading } }
            f.request("GET", "/v1/sync")
            val path = "/v1/circles/c/messages"
            f.request("GET", path)
            vm.send(" hello ")
            vm.send("hello")
            val id = vm.uiState.value.pending.single().clientUuid
            f.reply(status = 503)
            withTimeout(7000) { vm.uiState.first { it.error != null } }
            val first = f.request("POST", path).body.readUtf8()
            assertEquals(id, Json.parseToJsonElement(first).jsonObject.getValue("client_uuid").jsonPrimitive.content)
            f.reply(message("c", "confirmed"), 201)
            vm.send("hello")
            withTimeout(7000) { vm.uiState.first { it.pending.isEmpty() } }
            assertEquals(first, f.request("POST", path).body.readUtf8())
            assertEquals("confirmed", vm.uiState.value.messages.single().id)
            assertEquals(5, f.server.requestCount)
        } finally {
            vm.viewModelScope.cancel()
        }
    }
}
