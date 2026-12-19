package dev.risecircle.shell

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.SessionTokensResponse
import dev.risecircle.shell.core.network.createAuthApi
import dev.risecircle.shell.core.network.createCirclesApi
import dev.risecircle.shell.core.network.createProtectedAuthApi
import dev.risecircle.shell.core.session.LocalAccountCleaner
import dev.risecircle.shell.core.session.RefreshVault
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.feature.circles.CirclesRepository
import dev.risecircle.shell.feature.circles.CirclesViewModel
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class CirclesViewModelTest {
    private val dispatcher = StandardTestDispatcher()
    private val threads = object : AppDispatchers {
        override val main = dispatcher
        override val io = dispatcher
        override val default = dispatcher
    }
    private val server = MockWebServer()
    private val time = "2026-12-14T00:00:00Z"
    private val member = """{"principal_id":"u","display_name":"Alex","role":"member","joined_at":"$time"}"""
    private val request = """{"id":"r","circle_id":"c","status":"pending","invite_generation":1,"expires_at":"$time","created_at":"$time"}"""

    @Before
    fun start() {
        server.start()
        Dispatchers.setMain(dispatcher)
    }

    @After
    fun stop() {
        Dispatchers.resetMain()
        server.shutdown()
    }

    private fun reply(body: String, code: Int = 200) {
        server.enqueue(MockResponse().setResponseCode(code).setBody(body))
    }

    private fun page(items: String = "") = """{"items":[$items],"next_cursor":null,"server_time":"$time"}"""

    private fun circle(role: String) = """
        {"id":"c","name":"Morning Crew","capacity":6,"invite_generation":1,"leader_id":"leader",
         "role":"$role","member_count":2,"version":1,"created_at":"$time"}
    """.trimIndent()

    private suspend fun signedInModel(): CirclesViewModel {
        val origin = server.url("/")
        val vault = object : RefreshVault {
            private var refresh: String? = null
            private var logout = false
            override suspend fun saveRefreshToken(token: String) { refresh = token }
            override suspend fun readRefreshToken(): String? = refresh
            override suspend fun clearRefreshToken() { refresh = null }
            override suspend fun setPendingRemoteLogout(pending: Boolean) { logout = pending }
            override suspend fun isPendingRemoteLogout() = logout
        }
        val sessions = SessionManager(
            createAuthApi(origin, allowTestLoopback = true),
            createProtectedAuthApi(origin, allowTestLoopback = true),
            vault,
            object : LocalAccountCleaner {
                override suspend fun clearAll(): Unit = error("Unexpected sign-out")
            },
            threads
        )
        reply("""{"id":"u","email":"u@example.com","display_name":"Alex","zone":"UTC","state":"active","created_at":"$time"}""")
        sessions.onLoginSuccess(SessionTokensResponse("access", "refresh", 600, "session"))
        assertTrue(sessions.state.value is SessionState.Authenticated)
        assertEquals("/v1/me", server.takeRequest(1, TimeUnit.SECONDS)?.path)
        val api = createCirclesApi(origin, allowTestLoopback = true)
        return CirclesViewModel(CirclesRepository(api, sessions, threads))
    }

    @Test
    fun doubleTapSubmitsOneJoinAndClearsSecretBeforeTheResponse() = runTest(dispatcher) {
        val model = signedInModel()
        reply(request, 201)
        reply(page())
        reply(page(request))
        reply(page())
        model.updateJoinName("Morning Crew")
        model.updateJoinSecret("test-invite-only")
        model.requestJoin()
        assertEquals("", model.ui.value.joinSecret)
        model.requestJoin()
        val state = model.ui.first { !it.busy }
        assertEquals("r", state.myJoinRequests.single().id)
        val post = checkNotNull(server.takeRequest(1, TimeUnit.SECONDS))
        assertEquals("POST", post.method)
        assertEquals("/v1/join-requests", post.path)
        assertEquals("Bearer access", post.getHeader("Authorization"))
        assertTrue(post.body.readUtf8().contains("test-invite-only"))
        assertEquals(5, server.requestCount) // Profile, one submission, three hub reads.
    }

    @Test
    fun deniedCircleDoesNotFetchMembers() = runTest(dispatcher) {
        val model = signedInModel()
        reply("{}", 403)
        model.openCircle("denied")
        val state = model.ui.first { !it.busy }
        assertTrue(state.membershipLost)
        assertNull(state.activeCircle)
        assertTrue(state.members.isEmpty())
        assertEquals(2, server.requestCount)
    }

    @Test
    fun revokedMembershipDuringReloadCannotExposeTheOldRoster() = runTest(dispatcher) {
        val model = signedInModel()
        reply(circle("member"))
        reply(page(member))
        model.openCircle("c")
        assertEquals("Alex", model.ui.first { !it.busy }.members.single().displayName)
        reply(circle("member"))
        reply("{}", 403)
        model.openCircle("c")
        assertTrue(model.ui.value.members.isEmpty())
        val denied = model.ui.first { !it.busy }
        assertTrue(denied.membershipLost)
        assertNull(denied.activeCircle)
        assertTrue(denied.members.isEmpty())
    }

    @Test
    fun moderationDenialRequiresReloadAndMemberCannotSeeRequests() = runTest(dispatcher) {
        val model = signedInModel()
        reply(circle("leader"))
        reply(page(member))
        reply("{}", 403)
        model.openCircle("c")
        val failed = model.ui.first { !it.busy }
        assertTrue(failed.conflictReloadNeeded)
        assertFalse(failed.membershipLost)
        assertNull(failed.activeCircle)
        assertTrue(failed.members.isEmpty())

        reply(circle("member"))
        reply(page(member))
        model.openCircle("c")
        val refreshed = model.ui.first { !it.busy }
        assertEquals("member", refreshed.activeCircle?.role)
        assertTrue(refreshed.circleRequests.isEmpty())
        assertFalse(refreshed.conflictReloadNeeded)
        assertEquals(6, server.requestCount)
        model.pauseDetail()
        assertNull(model.ui.value.activeCircle)
        assertTrue(model.ui.value.members.isEmpty())
    }

    @Test
    fun conflictOffersReloadAndDoesNotResendSecret() = runTest(dispatcher) {
        val model = signedInModel()
        reply("{}", 409)
        model.updateJoinName("Morning Crew")
        model.updateJoinSecret("test-invite-only")
        model.requestJoin()
        assertTrue(model.ui.first { !it.busy }.conflictReloadNeeded)
        reply(page())
        reply(page())
        reply(page())
        model.refreshHub()
        val state = model.ui.first { !it.busy }
        assertFalse(state.conflictReloadNeeded)
        assertNull(state.error)
        assertEquals("", state.joinSecret)
        assertEquals(5, server.requestCount)
    }
}
