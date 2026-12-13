package dev.risecircle.shell

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.AcceptedResponse
import dev.risecircle.shell.core.network.MeProfileResponse
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.ResetGrantResponse
import dev.risecircle.shell.core.network.SessionTokensResponse
import dev.risecircle.shell.core.network.createAuthApi
import dev.risecircle.shell.core.network.createProtectedAuthApi
import dev.risecircle.shell.core.network.wire
import dev.risecircle.shell.core.session.LocalAccountCleaner
import dev.risecircle.shell.core.session.RefreshVault
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.io.File
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.jsonObject
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.mockwebserver.SocketPolicy
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private class InMemoryVault : RefreshVault {
    var token: String? = null
    var pendingLogout: Boolean = false
    override suspend fun saveRefreshToken(token: String) { this.token = token }
    override suspend fun readRefreshToken(): String? = token
    override suspend fun clearRefreshToken() { token = null }
    override suspend fun setPendingRemoteLogout(pending: Boolean) { pendingLogout = pending }
    override suspend fun isPendingRemoteLogout(): Boolean = pendingLogout
}

private class FakeCleaner : LocalAccountCleaner {
    val clears = AtomicInteger(0)
    override suspend fun clearAll() { clears.incrementAndGet() }
}

class AuthSessionTest {
    private val threads = object : AppDispatchers {
        override val main = Dispatchers.Default
        override val io = Dispatchers.IO
        override val default = Dispatchers.Default
    }
    private val meJson =
        """{"id":"11111111-1111-4111-8111-111111111111","email":"a@example.com","display_name":"Alice","zone":"UTC","state":"active","created_at":"2026-12-13T00:00:00Z"}"""

    @Test
    fun tenConcurrent401sTriggerOneRefreshPerGeneration() = runBlocking<Unit> {
        val dispatchers = threads
        val server = MockWebServer()
        val refreshCalls = AtomicInteger(0)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = when (request.path) {
                "/v1/auth/refresh" -> {
                    val count = refreshCalls.incrementAndGet()
                    MockResponse().setResponseCode(200).setBody(
                        """{"access_token":"fresh-$count","refresh_token":"r2","expires_in":600,"session_id":"22222222-2222-4222-8222-222222222222"}"""
                    )
                }
                "/v1/me" -> {
                    val auth = request.getHeader("Authorization")
                    if (auth == "Bearer fresh-1") {
                        MockResponse().setResponseCode(200).setBody(meJson)
                    } else {
                        MockResponse().setResponseCode(401).setBody(
                            """{"error":{"code":"unauthorized","message":"Unauthorized","request_id":"33333333-3333-4333-8333-333333333333","fields":[]}}"""
                        )
                    }
                }
                else -> MockResponse().setResponseCode(404)
            }
        }
        server.start()
        try {
            val origin = server.url("/")
            val vault = InMemoryVault().apply { token = "r1" }
            val cleaner = FakeCleaner()
            val manager = SessionManager(
                authApi = createAuthApi(origin, allowTestLoopback = true),
                protectedApi = createProtectedAuthApi(origin, allowTestLoopback = true),
                vault = vault,
                cleaner = cleaner,
                threads = dispatchers
            )
            // Seed initial login with stale access token "stale-0"
            manager.onLoginSuccess(
                SessionTokensResponse(
                    accessToken = "fresh-1",
                    refreshToken = "r1",
                    expiresIn = 600,
                    sessionId = "22222222-2222-4222-8222-222222222222"
                )
            )
            // Force a stale access token scenario by simulating 10 concurrent 401s on /v1/me -> 1 refresh
            vault.token = "r1"
            val staleField = SessionManager::class.java.getDeclaredField("accessToken")
            staleField.isAccessible = true
            staleField.set(manager, "stale-0")

            val results = (1..10).map {
                async { manager.fetchProfile() }
            }.awaitAll()

            assertEquals(1, refreshCalls.get())
            assertTrue(results.all { it is Outcome.Received })
            assertEquals("r2", vault.token)
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun lostRefreshResponseRequiresSignInWithoutResendingOldToken() = runBlocking<Unit> {
        val dispatchers = threads
        val server = MockWebServer()
        val refreshCalls = AtomicInteger(0)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = when (request.path) {
                "/v1/auth/refresh" -> {
                    refreshCalls.incrementAndGet()
                    MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST)
                }
                "/v1/me" -> MockResponse().setResponseCode(401).setBody(
                    """{"error":{"code":"unauthorized","message":"Unauthorized","request_id":"33333333-3333-4333-8333-333333333333","fields":[]}}"""
                )
                else -> MockResponse().setResponseCode(404)
            }
        }
        server.start()
        try {
            val origin = server.url("/")
            val vault = InMemoryVault().apply { token = "r1" }
            val cleaner = FakeCleaner()
            val manager = SessionManager(
                authApi = createAuthApi(origin, allowTestLoopback = true),
                protectedApi = createProtectedAuthApi(origin, allowTestLoopback = true),
                vault = vault,
                cleaner = cleaner,
                threads = dispatchers
            )
            val outcome = manager.fetchProfile()
            assertTrue(outcome is Outcome.Denied && outcome.status == 401)
            assertEquals(1, refreshCalls.get())
            assertNull(vault.token)
            assertTrue(manager.state.value is SessionState.SignedOut)
            assertTrue(cleaner.clears.get() >= 1)
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun offlineLogoutClearsLocallyAndMarksPendingRemoteLogout() = runBlocking<Unit> {
        val dispatchers = threads
        val server = MockWebServer()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = when (request.path) {
                "/v1/auth/logout" -> MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST)
                "/v1/me" -> MockResponse().setResponseCode(200).setBody(meJson)
                else -> MockResponse().setResponseCode(404)
            }
        }
        server.start()
        try {
            val origin = server.url("/")
            val vault = InMemoryVault()
            val cleaner = FakeCleaner()
            val manager = SessionManager(
                authApi = createAuthApi(origin, allowTestLoopback = true),
                protectedApi = createProtectedAuthApi(origin, allowTestLoopback = true),
                vault = vault,
                cleaner = cleaner,
                threads = dispatchers
            )
            manager.onLoginSuccess(
                SessionTokensResponse(
                    accessToken = "a1",
                    refreshToken = "r1",
                    expiresIn = 600,
                    sessionId = "22222222-2222-4222-8222-222222222222"
                )
            )
            manager.logout(allDevices = false)
            assertNull(vault.token)
            assertTrue(vault.pendingLogout)
            assertTrue(cleaner.clears.get() >= 1)
            val state = manager.state.value as SessionState.SignedOut
            assertTrue(state.pendingRemoteLogout)
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun authWireMatchesServerContracts() {
        val accepted = wire.decodeFromString<AcceptedResponse>("""{"status":"accepted"}""")
        assertEquals("accepted", accepted.status)
        val grant = wire.decodeFromString<ResetGrantResponse>("""{"reset_grant":"abc","expires_in":300}""")
        assertEquals(300, grant.expiresIn)
        val profile = wire.decodeFromString<MeProfileResponse>(meJson)
        assertEquals("Alice", profile.displayName)
    }

    @Test
    fun authWireMatchesEveryStatusContract() {
        val contractsDir = File(System.getProperty("rise.contracts"))
        val errorsJson = File(contractsDir, "errors.json").readText()
        val parsedErrors = kotlinx.serialization.json.Json.parseToJsonElement(errorsJson)
        assertTrue(parsedErrors is kotlinx.serialization.json.JsonObject)
        for (status in listOf("400", "401", "422", "429", "503")) {
            val elem = parsedErrors.jsonObject[status]!!
            val env = wire.decodeFromJsonElement<dev.risecircle.shell.core.network.Envelope>(elem)
            assertTrue(env.error.code.isNotEmpty())
        }
        val tokens = wire.decodeFromString<SessionTokensResponse>(
            """{"access_token":"jwt","refresh_token":"ref","expires_in":600,"session_id":"22222222-2222-4222-8222-222222222222"}"""
        )
        assertEquals(600, tokens.expiresIn)
    }
}
