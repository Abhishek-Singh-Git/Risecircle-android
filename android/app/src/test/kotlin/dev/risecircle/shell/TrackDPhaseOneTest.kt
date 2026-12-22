package dev.risecircle.shell

import androidx.lifecycle.viewModelScope
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.createAuthApi
import dev.risecircle.shell.core.network.createSafetyApi
import dev.risecircle.shell.core.network.originRetrofit
import dev.risecircle.shell.core.push.InboxActions
import dev.risecircle.shell.core.push.InboxItem
import dev.risecircle.shell.core.push.InboxResponse
import dev.risecircle.shell.core.push.InboxViewModel
import dev.risecircle.shell.core.push.InboxWrites
import dev.risecircle.shell.core.push.NotificationPrefItem
import dev.risecircle.shell.core.push.createPushApi
import dev.risecircle.shell.core.push.currentItems
import dev.risecircle.shell.core.realtime.RealtimeConnectionState
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.feature.auth.AuthRepository
import dev.risecircle.shell.feature.auth.AuthViewModel
import dev.risecircle.shell.feature.chat.ChatScope
import dev.risecircle.shell.feature.chat.ChatViewModel
import dev.risecircle.shell.feature.chat.draftOwner
import dev.risecircle.shell.feature.chat.validMessage
import dev.risecircle.shell.feature.safety.SafetyRepository
import dev.risecircle.shell.feature.safety.SafetyViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class TrackDPhaseOneTest {
    private val f = IntegrationFixture()
    private val id = "11111111-1111-4111-8111-111111111111"
    private val now = "2026-12-22T01:00:00Z"
    private val later = "2026-12-24T01:00:00Z"
    private val preferences = "/v1/me/notification-preferences"
    private fun auth() = AuthRepository(createAuthApi(f.origin, true), f.sessions, f.threads)
    private fun inbox() = InboxViewModel(InboxActions(f.sessions, createPushApi(f.origin, true),
        originRetrofit(f.origin, false).create(InboxWrites::class.java)))

    @Before fun start() {
        f.server.start()
        Dispatchers.setMain(Dispatchers.Default)
    }

    @After fun close() {
        Dispatchers.resetMain()
        f.server.shutdown()
    }

    @Test fun resendSuppliesRequiredPurposeWithoutCredentials() = runBlocking<Unit> {
        f.reply("""{"status":"accepted"}""", 202)
        assertTrue(auth().resendVerificationOtp(" hello@example.com ") is Outcome.Received)
        val request = f.request("POST", "/v1/auth/otp/send", null)
        assertEquals(Json.parseToJsonElement("""{"email":"hello@example.com","purpose":"register_verify"}"""),
            Json.parseToJsonElement(request.body.readUtf8()))
    }

    @Test fun leavingAuthClearsSecretsAndChecksButKeepsEmail() {
        val model = AuthViewModel(auth(), f.sessions)
        model.updateEmail("hello@example.com")
        model.updatePassword("sample only")
        model.updateNewPassword("changed")
        model.updateTermsAccepted(true)
        model.updateAdultConfirmed(true)
        model.updateOtpCode("x12345 67")
        assertEquals("123456", model.ui.value.otpCode)
        model.clearSecretsOnLeave()
        val state = model.ui.value
        assertTrue(state.password.isEmpty() && state.newPassword.isEmpty() && state.otpCode.isEmpty())
        assertFalse(state.adultConfirmed || state.termsAccepted || model.hasResetGrant)
        assertEquals("hello@example.com", state.email)
        assertEquals(0, f.server.requestCount)
    }

    @Test fun inboxFiltersExpiredMalformedAndDuplicateRowsAgainstServerTime() {
        val item = InboxItem(id, "chat", "circle", id, "Update", now, later)
        val expiredId = id.replace('1', '3')
        val page = InboxResponse(listOf(item.copy(id = "untrusted"), item.copy(id = expiredId, expiresAt = now),
            item.copy(id = expiredId, expiresAt = "invalid"), item, item), serverTime = now)
        assertEquals(listOf(item), page.currentItems())
        assertTrue(page.copy(serverTime = "invalid").currentItems().isEmpty())
    }

    @Test fun markReadRechecksServerAndDenialRemovesPrivateRows() = runBlocking<Unit> {
        f.signIn()
        val model = inbox()
        try {
            val page = """{"items":[{"id":"$id","category":"chat","target_kind":"circle","target_id":"$id","summary":"sample","created_at":"$now","expires_at":"$later"}],"server_time":"$now"}"""
            f.reply(page, 200)
            model.refresh()
            withTimeout(6000) { model.ui.first { it.result is Outcome.Received } }
            f.request("GET", "/v1/inbox")
            model.markRead(id.replace('1', '2'))
            assertEquals(2, f.server.requestCount)
            f.reply(status = 204)
            f.reply(status = 403)
            model.markRead(id)
            withTimeout(6000) { model.ui.first { it.result is Outcome.Denied } }
            f.request("POST", "/v1/inbox/$id/read")
            f.request("GET", "/v1/inbox")
            assertNull(model.ui.value.marking)
            assertEquals(4, f.server.requestCount)
        } finally { model.viewModelScope.cancel() }
    }

    @Test fun preferencesKeepUnsavedChoicesOnOutageThenUseConfirmedValues() = runBlocking<Unit> {
        f.signIn()
        val model = inbox()
        try {
            val data = """{"items":[{"category":"chat","push_enabled":false,"quiet_hours_enabled":true}],"server_time":"$now"}"""
            f.reply(data, 200)
            model.loadPreferences()
            withTimeout(6000) { model.prefs.first { it.result is Outcome.Received } }
            f.request("GET", preferences)
            val choice = NotificationPrefItem("chat", true, true)
            model.change(choice)
            f.reply(status = 503)
            model.save()
            val failure = withTimeout(6000) { model.prefs.first { it.warning != null } }
            assertEquals(listOf(choice), failure.edits)
            assertFalse(failure.saved)
            val body = f.request("PUT", preferences).body.readUtf8()
            f.reply(data.replace("false", "true"), 200)
            model.save()
            val success = withTimeout(6000) { model.prefs.first { it.saved } }
            assertEquals(body, f.request("PUT", preferences).body.readUtf8())
            assertEquals(listOf(choice), (success.result as Outcome.Received).value.items)
            assertNull(success.edits)
        } finally { model.viewModelScope.cancel() }
    }

    @Test fun deniedBlockRefreshHidesOldListAndKeepsLocalSuppression() = runBlocking<Unit> {
        f.signIn()
        val model = SafetyViewModel(SafetyRepository(createSafetyApi(f.origin, true), f.sessions, f.threads))
        try {
            f.reply("""{"items":[{"blocked_principal_id":"$id","updated_at":"$now"}],"server_time":"$now"}""", 200)
            model.refreshBlocks()
            withTimeout(6000) { model.ui.first { it.blocks.isNotEmpty() } }
            f.request("GET", "/v1/blocks")
            f.reply(status = 403)
            model.refreshBlocks()
            val denied = withTimeout(6000) { model.ui.first { it.error != null } }
            f.request("GET", "/v1/blocks")
            assertTrue(denied.blocks.isEmpty())
            assertTrue(id in denied.hiddenTargets)
        } finally { model.viewModelScope.cancel() }
    }

    @Test fun chatCountsUnicodeAndSeparatesAccountSessionCircleAndJoinTime() = runBlocking<Unit> {
        assertFalse(validMessage(" \n "))
        val pair = String(Character.toChars(0x1D11E))
        assertTrue(validMessage(pair.repeat(2000)))
        assertFalse(validMessage(pair.repeat(2000) + "a"))
        f.signIn()
        val session = f.sessions.state.value as SessionState.Authenticated
        val scope = ChatScope(session.draftOwner(), id, now)
        assertNotEquals(scope.epoch, ChatScope(session.copy(sessionId = "other").draftOwner(), id, now).epoch)
        assertNotEquals(scope.epoch, scope.copy(owner = session.copy(profile = session.profile.copy(id = "b")).draftOwner()).epoch)
        assertNotEquals(scope.epoch, scope.copy(circle = "another").epoch)
        assertNotEquals(scope.epoch, scope.copy(joinedAt = later).epoch)
        assertFalse(scope.epoch.contains(id))
    }

    @Test fun syncContinuesUntilHeadAndStopsAtSnapshotBoundary() = runBlocking<Unit> {
        f.signIn()
        fun page(cursor: Int, snapshot: Boolean) =
            """{"stream":"circle:$id","head_seq":2,"snapshot_required":$snapshot,"changes":[],"next_cursor":$cursor}"""
        f.reply(page(1, false), 200)
        f.reply(page(2, true), 200)
        val client = f.realtime
        client.subscribe("circle:$id")
        assertTrue(f.request("GET", "/v1/sync").path.orEmpty().contains("cursor=0"))
        assertTrue(f.request("GET", "/v1/sync").path.orEmpty().contains("cursor=1"))
        assertEquals(RealtimeConnectionState.SnapshotRequired, client.connectionState.value)
        client.unsubscribe("circle:$id")
        assertFalse(client.isSubscribed("circle:$id"))
    }

    @Test fun confirmedReactionAndDeleteUpdateOnlyTheSelectedMessage() = runBlocking<Unit> {
        f.signIn()
        val chat = ChatViewModel(f.chat, f.realtime, f.threads)
        try {
            f.reply("""{"stream":"circle:c","head_seq":0,"snapshot_required":false,"changes":[],"next_cursor":0}""", 200)
            val row = """{"id":"m","circle_id":"c","sender":{"id":"u","display_name":"User"},"text":"One","version":1,"reactions":{},"created_at":"$now"}"""
            f.reply("""{"items":[$row]}""", 200)
            chat.openCircle("c")
            withTimeout(6000) { chat.uiState.first { it.messages.size == 1 } }
            f.request("GET", "/v1/sync")
            f.request("GET", "/v1/circles/c/messages")
            chat.react("m", "not-a-reaction")
            f.reply("""{"message_id":"m","version":2,"reactions":{"heart":1},"my_reaction":"heart"}""", 200)
            chat.react("m", "heart")
            withTimeout(6000) { chat.uiState.first { it.messages.singleOrNull()?.myReaction == "heart" } }
            assertEquals("""{"kind":"heart"}""", f.request("PUT", "/v1/messages/m/reaction").body.readUtf8())
            f.reply(status = 204)
            chat.deleteMessage("m")
            withTimeout(6000) { chat.uiState.first { it.messages.isEmpty() } }
            f.request("DELETE", "/v1/messages/m")
            chat.pause()
            assertFalse(chat.editor.value.authorized)
            assertEquals(5, f.server.requestCount)
        } finally { chat.viewModelScope.cancel() }
    }
}
