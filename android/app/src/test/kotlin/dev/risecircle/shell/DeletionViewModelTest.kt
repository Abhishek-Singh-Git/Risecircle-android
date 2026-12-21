package dev.risecircle.shell

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.SessionTokensResponse
import dev.risecircle.shell.core.network.createAuthApi
import dev.risecircle.shell.core.network.createProtectedAuthApi
import dev.risecircle.shell.core.session.LocalAccountCleaner
import dev.risecircle.shell.core.session.RefreshVault
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.feature.profile.deletion.DeletionRepository
import dev.risecircle.shell.feature.profile.deletion.DeletionViewModel
import dev.risecircle.shell.feature.profile.deletion.PushStateCleaner
import dev.risecircle.shell.feature.profile.deletion.createDeletionApi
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
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class DeletionViewModelTest {
    private val dispatcher = StandardTestDispatcher()
    private val threads = object : AppDispatchers {
        override val main = dispatcher
        override val io = dispatcher
        override val default = dispatcher
    }
    private val server = MockWebServer()
    private val time = "2026-12-21T00:00:00Z"

    private var cleanCount = 0
    private var pushWipeCount = 0
    private var refreshClearedCount = 0
    private lateinit var sessions: SessionManager

    @Before
    fun start() {
        cleanCount = 0
        pushWipeCount = 0
        refreshClearedCount = 0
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

    private suspend fun signedInModel(): DeletionViewModel {
        val origin = server.url("/")
        val vault = object : RefreshVault {
            private var refresh: String? = null
            private var logout = false
            override suspend fun saveRefreshToken(token: String) { refresh = token }
            override suspend fun readRefreshToken(): String? = refresh
            override suspend fun clearRefreshToken() {
                refresh = null
                refreshClearedCount += 1
            }
            override suspend fun setPendingRemoteLogout(pending: Boolean) { logout = pending }
            override suspend fun isPendingRemoteLogout() = logout
        }
        sessions = SessionManager(
            createAuthApi(origin, allowTestLoopback = true),
            createProtectedAuthApi(origin, allowTestLoopback = true),
            vault,
            object : LocalAccountCleaner {
                override suspend fun clearAll() { cleanCount += 1 }
            },
            threads
        )
        reply("""{"id":"u","email":"u@example.com","display_name":"Alex","zone":"UTC","state":"active","created_at":"$time"}""")
        sessions.onLoginSuccess(SessionTokensResponse("access", "refresh", 600, "session"))
        assertTrue(sessions.state.value is SessionState.Authenticated)
        assertEquals("/v1/me", server.takeRequest(1, TimeUnit.SECONDS)?.path)

        val repo = DeletionRepository(
            api = createDeletionApi(origin, allowTestLoopback = true),
            sessions = sessions,
            pushCleaner = object : PushStateCleaner {
                override suspend fun clearPushState() { pushWipeCount += 1 }
            },
            threads = threads
        )
        return DeletionViewModel(repo)
    }

    @Test
    fun ownedCircleBlockerPreventsDeletionAndShowsBlockers() = runTest(dispatcher) {
        val model = signedInModel()
        reply("""{"can_delete":false,"owned_circles":[{"circle_id":"c1","name":"Morning Crew","member_count":3}]}""")
        model.loadImpact()
        val ui = model.ui.first { !it.loadingImpact }

        val impact = checkNotNull(ui.impact)
        assertFalse(impact.canDelete)
        assertEquals("Morning Crew", impact.ownedCircles.single().name)

        model.updatePassword("CorrectHorseBatteryStaple99!")
        model.updateConfirmed(true)
        model.submitDeletion()
        val after = model.ui.first { !it.submitting }

        assertNull(after.receipt)
        assertTrue(after.error?.contains("Transfer ownership") == true)
        assertEquals(0, cleanCount)
        assertEquals(0, pushWipeCount)
        assertTrue(sessions.state.value is SessionState.Authenticated)
    }

    @Test
    fun offlineFailureDoesNotClaimSuccessOrWipeSession() = runTest(dispatcher) {
        val model = signedInModel()
        reply("""{"can_delete":true,"owned_circles":[]}""")
        model.loadImpact()
        model.ui.first { !it.loadingImpact }
        server.takeRequest(1, TimeUnit.SECONDS)

        reply("""{"error":{"code":"unavailable","message":"down","request_id":"4c582031-672e-42fc-bf87-ec51f9bf2b0a","fields":[]}}""", 503)
        model.updatePassword("CorrectHorseBatteryStaple99!")
        model.updateConfirmed(true)
        model.submitDeletion()
        val after = model.ui.first { !it.submitting }

        assertNull(after.receipt)
        assertTrue(after.error?.contains("NOT deleted") == true)
        assertEquals("", after.password)
        assertEquals(0, cleanCount)
        assertEquals(0, pushWipeCount)
        assertTrue(sessions.state.value is SessionState.Authenticated)
    }

    @Test
    fun unknownOutcomeDoesNotWipeSessionOrClaimSuccess() = runTest(dispatcher) {
        val model = signedInModel()
        reply("""{"can_delete":true,"owned_circles":[]}""")
        model.loadImpact()
        model.ui.first { !it.loadingImpact }
        server.takeRequest(1, TimeUnit.SECONDS)

        server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))
        model.updatePassword("CorrectHorseBatteryStaple99!")
        model.updateConfirmed(true)
        model.submitDeletion()
        val after = model.ui.first { !it.submitting }

        assertNull(after.receipt)
        assertTrue(after.error?.contains("unknown") == true)
        assertEquals(0, cleanCount)
        assertEquals(0, pushWipeCount)
        assertTrue(sessions.state.value is SessionState.Authenticated)
    }

    @Test
    fun acceptedDeletionClearsLocalSessionAndChecksHeaderStatus() = runTest(dispatcher) {
        val model = signedInModel()
        reply("""{"can_delete":true,"owned_circles":[]}""")
        model.loadImpact()
        model.ui.first { !it.loadingImpact }
        assertEquals("/v1/me/deletion-impact", server.takeRequest(1, TimeUnit.SECONDS)?.path)

        val token = "opaque-receipt-token-value-123456"
        val reqId = "4c582031-672e-42fc-bf87-ec51f9bf2b0a"
        reply("""{"request_id":"$reqId","receipt_token":"$token","status":"pending","completed_at":null,"expires_at":"$time"}""", 202)
        model.updatePassword("CorrectHorseBatteryStaple99!")
        model.updateConfirmed(true)
        model.submitDeletion()
        val submitted = model.ui.first { !it.submitting }

        val deleteReq = server.takeRequest(1, TimeUnit.SECONDS)
        assertEquals("/v1/me/deletion", deleteReq?.path)
        assertEquals("POST", deleteReq?.method)
        assertEquals("Bearer access", deleteReq?.getHeader("Authorization"))

        assertEquals(1, cleanCount)
        assertEquals(1, pushWipeCount)
        assertTrue(refreshClearedCount >= 1)
        assertTrue(sessions.state.value is SessionState.SignedOut)
        assertEquals("", submitted.password)
        assertEquals("pending", submitted.receipt?.status)
        assertEquals(token, submitted.receipt?.receiptToken)

        reply("""{"request_id":"$reqId","receipt_token":null,"status":"completed","completed_at":"$time","expires_at":"$time"}""", 200)
        model.checkStatus()
        val checked = model.ui.first { !it.checkingStatus }

        val statusReq = server.takeRequest(1, TimeUnit.SECONDS)
        assertEquals("/v1/erasure-status", statusReq?.path)
        assertEquals(token, statusReq?.getHeader("X-Erasure-Receipt"))
        assertNull(statusReq?.getHeader("Authorization"))
        assertEquals("completed", checked.receipt?.status)
        assertEquals(token, checked.receipt?.receiptToken)
    }

    @Test
    fun doubleTapGuardSubmitsOnce() = runTest(dispatcher) {
        val model = signedInModel()
        reply("""{"can_delete":true,"owned_circles":[]}""")
        model.loadImpact()
        model.ui.first { !it.loadingImpact }
        assertEquals("/v1/me/deletion-impact", server.takeRequest(1, TimeUnit.SECONDS)?.path)

        val token = "double-tap-receipt-token-123456"
        val reqId = "4c582031-672e-42fc-bf87-ec51f9bf2b0a"
        reply("""{"request_id":"$reqId","receipt_token":"$token","status":"pending","completed_at":null,"expires_at":"$time"}""", 202)

        model.updatePassword("CorrectHorseBatteryStaple99!")
        model.updateConfirmed(true)
        model.submitDeletion()
        model.submitDeletion()
        model.ui.first { !it.submitting }

        assertEquals("/v1/me/deletion", server.takeRequest(1, TimeUnit.SECONDS)?.path)
        assertNull(server.takeRequest(200, TimeUnit.MILLISECONDS))
        assertEquals(1, cleanCount)
    }
}
