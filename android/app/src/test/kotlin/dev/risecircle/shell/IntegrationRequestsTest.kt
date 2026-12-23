package dev.risecircle.shell

import android.app.Application
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.network.SessionTokensResponse
import dev.risecircle.shell.core.network.appEndpoint
import dev.risecircle.shell.core.network.appOrigin
import dev.risecircle.shell.core.network.createAuthApi
import dev.risecircle.shell.core.network.createProtectedAuthApi
import dev.risecircle.shell.core.network.originRetrofit
import dev.risecircle.shell.core.push.BindDisposition
import dev.risecircle.shell.core.push.DeviceBindingResponse
import dev.risecircle.shell.core.push.InboxActions
import dev.risecircle.shell.core.push.InboxTarget
import dev.risecircle.shell.core.push.InboxWrites
import dev.risecircle.shell.core.push.NotificationPrefItem
import dev.risecircle.shell.core.push.bindDisposition
import dev.risecircle.shell.core.push.createPushApi
import dev.risecircle.shell.core.realtime.RealtimeClient
import dev.risecircle.shell.core.realtime.createSyncApi
import dev.risecircle.shell.core.realtime.eventRequest
import dev.risecircle.shell.core.realtime.eventsUrl
import dev.risecircle.shell.core.session.LocalAccountCleaner
import dev.risecircle.shell.core.session.RefreshVault
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.feature.chat.ChatRepository
import dev.risecircle.shell.feature.chat.createChatApi
import dev.risecircle.shell.feature.consent.ConsentRepository
import dev.risecircle.shell.feature.consent.ContractCreateRequestDto
import dev.risecircle.shell.feature.consent.ContractReplaceRequestDto
import dev.risecircle.shell.feature.consent.createConsentApi
import dev.risecircle.shell.feature.consent.sendRevocation
import dev.risecircle.shell.feature.goals.GoalsRepository
import dev.risecircle.shell.feature.goals.createGoalsApi
import dev.risecircle.shell.feature.partners.PartnersRepository
import dev.risecircle.shell.feature.partners.createPartnersApi
import dev.risecircle.shell.feature.today.PendingLogEntry
import dev.risecircle.shell.feature.today.PendingLogStore
import dev.risecircle.shell.feature.today.TodayRepository
import dev.risecircle.shell.feature.today.createTodayApi
import dev.risecircle.shell.feature.today.sendLog
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.WebSocketListener
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

internal class IntegrationFixture {
    val server = MockWebServer()
    val origin get() = server.url("/")
    val threads = object : AppDispatchers {
        override val main = Dispatchers.Default
        override val io = Dispatchers.IO
        override val default = Dispatchers.Default
    }
    val vault = object : RefreshVault {
        private var refresh: String? = null
        private var pending = false
        override suspend fun saveRefreshToken(token: String) { refresh = token }
        override suspend fun readRefreshToken() = refresh
        override suspend fun clearRefreshToken() { refresh = null }
        override suspend fun setPendingRemoteLogout(pending: Boolean) { this.pending = pending }
        override suspend fun isPendingRemoteLogout() = pending
    }
    val scheduled = mutableListOf<String?>()
    val purgedSessions = mutableListOf<String>()
    fun manager() = SessionManager(
        createAuthApi(origin, true), createProtectedAuthApi(origin, true), vault,
        object : LocalAccountCleaner { override suspend fun clearAll() = Unit },
        threads, purgeOnLogout = { purgedSessions.add(it.sessionId) }
    ) { scheduled.add(it) }
    val sessions by lazy { manager() }
    val realtime by lazy { RealtimeClient(createSyncApi(origin, true), sessions, threads) }
    val chat by lazy { ChatRepository(createChatApi(origin, true), sessions) }
    val profile = """{"id":"u","email":"u@example.com","display_name":"User","zone":"UTC","state":"active","created_at":"2026-12-21T00:00:00Z"}"""

    fun reply(body: String = "", status: Int = 403) {
        server.enqueue(MockResponse().setResponseCode(status).setBody(body))
    }

    fun request(method: String, path: String, header: String? = "Bearer raw"): RecordedRequest {
        val req = checkNotNull(server.takeRequest(5, TimeUnit.SECONDS)) { "No $method $path" }
        assertEquals(method, req.method)
        assertEquals(path, req.path?.substringBefore('?'))
        assertEquals(listOfNotNull(header), req.headers.values("Authorization"))
        return req
    }

    suspend fun signIn(token: String = "raw") {
        reply(profile, 200)
        assertTrue(sessions.onLoginSuccess(SessionTokensResponse(token, "refresh", 600, "sid")) is Outcome.Received)
        request("GET", "/v1/me", "Bearer $token")
    }
}

class IntegrationRequestsTest {
    private val f = IntegrationFixture()

    @Before fun start() = runBlocking<Unit> {
        f.server.start()
        f.signIn()
    }
    @After fun stop() { f.server.shutdown() }

    // A non-refreshable denial lets us check each actual outbound request without success fixtures.
    private suspend fun expect(method: String, path: String, action: suspend () -> Unit) {
        f.reply()
        action()
        f.request(method, "/v1/$path")
    }

    @Test fun chatHeaders() = runBlocking {
        val repo = f.chat
        expect("GET", "circles/c/messages") { repo.listMessages("c") }
        expect("POST", "circles/c/messages") { repo.sendMessage("c", "hello", "id") }
        expect("DELETE", "messages/m") { repo.deleteMessage("m") }
        expect("PUT", "messages/m/reaction") { repo.putReaction("m", "heart") }
        expect("DELETE", "messages/m/reaction") { repo.deleteReaction("m") }
    }

    @Test fun consentHeadersIncludingForegroundAndQueuedRevocation() = runBlocking {
        val api = createConsentApi(f.origin, true)
        val repo = ConsentRepository(Application(), api, f.sessions, f.threads)
        val expires = "2026-12-29T00:00:00Z"
        expect("GET", "me/contracts") { repo.listContracts() }
        expect("POST", "circles/c/contracts") {
            repo.offerContract("c", ContractCreateRequestDto("h", listOf("support"), expiresAt = expires))
        }
        expect("POST", "contracts/k/accept") { repo.acceptContract("k", 1) }
        expect("POST", "contracts/k/decline") { repo.declineContract("k", 1) }
        expect("POST", "contracts/k/replace") {
            repo.replaceContract("k", ContractReplaceRequestDto(1, listOf("support"), expiresAt = expires))
        }
        // Same production call after foreground persistence or worker dequeue. No Android storage in JVM tests.
        for (id in listOf("direct", "queued")) {
            expect("POST", "contracts/$id/revoke") { f.sessions.sendRevocation(api, id) }
        }
        expect("PUT", "me/hidden-apps") { repo.putHiddenApps(emptyList()) }
    }

    @Test fun retriedRequestGetsTheRotatedBearer() = runBlocking<Unit> {
        f.reply(status = 401)
        f.reply("""{"access_token":"fresh","refresh_token":"next","expires_in":600,"session_id":"sid"}""", 200)
        f.reply("""{"items":[]}""", 200)
        assertTrue(f.chat.listMessages("c") is Outcome.Received)
        f.request("GET", "/v1/circles/c/messages")
        f.request("POST", "/v1/auth/refresh", null)
        f.request("GET", "/v1/circles/c/messages", "Bearer fresh")
    }

    @Test fun goalHeaders() = runBlocking {
        val repo = GoalsRepository(createGoalsApi(f.origin, true), f.sessions)
        expect("GET", "goals") { repo.listGoals() }
        expect("POST", "goals") { repo.createGoal("Walk", 1, "km") }
        expect("PATCH", "goals/g") { repo.updateGoal("g", "Walk", 2, 1) }
        expect("DELETE", "goals/g") { repo.deleteGoal("g") }
    }

    @Test fun partnerHeaders() = runBlocking {
        val repo = PartnersRepository(createPartnersApi(f.origin, true), f.sessions)
        expect("PUT", "me/availability") { repo.setAvailability("c", "2026-12-21", true) }
        expect("GET", "me/assignments") { repo.listAssignments() }
    }

    @Test fun todayHeadersIncludingQueuedLogAndStableId() = runBlocking {
        val context = Application()
        val api = createTodayApi(f.origin, true)
        val repo = TodayRepository(context, api, f.sessions, PendingLogStore(context, f.threads))
        expect("GET", "me/today") { repo.getToday() }
        expect("GET", "me/feed") { repo.getFeed() }
        val entry = PendingLogEntry("uuid", "sid", "g", "2026-12-21", 1, 0L)
        repeat(2) {
            f.reply()
            f.sessions.sendLog(api, entry)
            val body = f.request("POST", "/v1/goals/g/logs").body.readUtf8()
            assertTrue(body.contains("\"client_uuid\":\"uuid\""))
        }
        expect("PATCH", "logs/l") { repo.patchLog("l", 1, 1) }
        expect("DELETE", "logs/l") { repo.deleteLog("l") }
    }

    @Test fun syncAndWebSocketUpgradeUseBearerOnce() = runBlocking {
        expect("GET", "sync") { f.realtime.subscribe("circle:c") }
        f.realtime.unsubscribe("circle:c")
        val request = eventRequest(eventsUrl, "raw")
        assertTrue(request.url.isHttps)
        assertNull(request.url.query)
        // Only the test changes the transport destination. Inspect an actual OkHttp upgrade attempt.
        val client = OkHttpClient()
        f.reply()
        val socket = client.newWebSocket(
            request.newBuilder().url(f.server.url("/v1/events")).build(),
            object : WebSocketListener() {}
        )
        try {
            val upgrade = f.request("GET", "/v1/events")
            assertEquals("websocket", upgrade.getHeader("Upgrade")?.lowercase())
        } finally {
            socket.cancel()
            client.dispatcher.executorService.shutdown()
        }
    }

    @Test fun debugOriginPreservesExplicitOriginsAndTransfers() {
        val loopback = "https://127.0.0.1:8443/".toHttpUrl()
        assertTrue(appOrigin.isHttps)
        assertEquals(appOrigin, appEndpoint(loopback, false))
        assertEquals(loopback, appEndpoint(loopback, true))
        assertEquals(f.origin, appEndpoint(f.origin, false))
        assertEquals(appOrigin.host, eventRequest(eventsUrl, "raw").url.host)
        assertTrue(runCatching { eventRequest("ws://127.0.0.1/v1/events", "raw") }.isFailure)
        assertTrue(runCatching { eventRequest("wss://other.invalid/v1/events", "raw") }.isFailure)
    }

    @Test fun inboxWritesAndReauthorizedTap() = runBlocking {
        val dismissed = mutableListOf<String>()
        val actions = InboxActions(
            f.sessions, createPushApi(f.origin, true),
            originRetrofit(f.origin, false).create(InboxWrites::class.java),
            dismiss = { dismissed.add(it) }
        )
        val id = "11111111-1111-4111-8111-111111111111"
        val time = "2026-12-21T00:00:00Z"
        val prefs = """{"items":[{"category":"chat","push_enabled":true,"quiet_hours_enabled":false}]}"""
        f.reply(prefs.dropLast(1) + ""","server_time":"$time"}""", 200)
        assertTrue(actions.updatePreferences(listOf(NotificationPrefItem("chat", true, false))) is Outcome.Received)
        val body = f.request("PUT", "/v1/me/notification-preferences").body.readUtf8()
        assertEquals(Json.parseToJsonElement(prefs), Json.parseToJsonElement(body))
        expect("GET", "me/notification-preferences") { actions.preferences() }
        actions.resolveTap("malformed")
        assertNull(actions.pendingTarget.value)
        val item = """{"id":"$id","category":"chat","target_kind":"message","target_id":"m","summary":"hello","created_at":"$time","expires_at":"2026-12-30T00:00:00Z"}"""
        f.reply("""{"items":[$item],"server_time":"$time"}""", 200)
        actions.resolveTap(id)
        f.request("GET", "/v1/inbox")
        assertEquals(InboxTarget("sid", id), actions.pendingTarget.value)
        expect("GET", "inbox") { actions.resolveTap(id) }
        assertNull(actions.pendingTarget.value)
        f.reply(status = 403)
        assertTrue(actions.markRead(id) is Outcome.Denied)
        f.request("POST", "/v1/inbox/$id/read")
        assertTrue(dismissed.isEmpty())
        f.server.enqueue(MockResponse().setResponseCode(204))
        assertTrue(actions.markRead(id) is Outcome.Received)
        assertEquals(listOf(id), dismissed)
        f.request("POST", "/v1/inbox/$id/read")
        assertNull(f.server.takeRequest(100, TimeUnit.MILLISECONDS))
    }

    @Test fun unknownBindingRetriesAndDenialFails() {
        assertEquals(BindDisposition.RETRY, bindDisposition(Outcome.Unknown))
        assertEquals(BindDisposition.RETRY, bindDisposition(Outcome.Unavailable()))
        assertEquals(BindDisposition.DENIED, bindDisposition(Outcome.Denied(403, Problem.FORBIDDEN)))
        val bound = DeviceBindingResponse("dev", "android", 1, "2026-12-21T00:00:00Z")
        assertEquals(BindDisposition.DONE, bindDisposition(Outcome.Received(bound)))
    }
}
