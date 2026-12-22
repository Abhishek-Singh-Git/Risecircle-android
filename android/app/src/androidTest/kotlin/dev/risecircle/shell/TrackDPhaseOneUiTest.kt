package dev.risecircle.shell

import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.core.network.CircleView
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.push.InboxItem
import dev.risecircle.shell.core.push.InboxResponse
import dev.risecircle.shell.core.push.InboxScreen
import dev.risecircle.shell.core.push.InboxUi
import dev.risecircle.shell.core.push.NotificationPrefItem
import dev.risecircle.shell.core.push.PreferencesResponse
import dev.risecircle.shell.core.push.PreferencesScreen
import dev.risecircle.shell.core.push.PreferencesUi
import dev.risecircle.shell.core.realtime.RealtimeConnectionState
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.RiseTheme
import dev.risecircle.shell.feature.auth.AuthUiState
import dev.risecircle.shell.feature.auth.SignInScreen
import dev.risecircle.shell.feature.chat.ChatControls
import dev.risecircle.shell.feature.chat.ChatScreen
import dev.risecircle.shell.feature.chat.ChatUiState
import dev.risecircle.shell.feature.chat.MessageAuthorDto
import dev.risecircle.shell.feature.chat.MessageViewDto
import dev.risecircle.shell.feature.chat.PendingChatMessage
import dev.risecircle.shell.feature.chat.ReactionCountsDto
import dev.risecircle.shell.feature.circles.CircleDetailScreen
import dev.risecircle.shell.feature.circles.CirclesUiState
import dev.risecircle.shell.feature.safety.SafetyUiState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test

class TrackDPhaseOneUiTest {
    @get:Rule val ui = createComposeRule()
    private val id = "11111111-1111-4111-8111-111111111111"
    private val circleId = "22222222-2222-4222-8222-222222222222"
    private val now = "2026-12-22T00:00:00Z"
    private val item = InboxItem(id, "chat", "circle", circleId, "Circle update", now, "2026-12-23T00:00:00Z")

    private fun render(dark: Boolean = false, scale: Float = 2f, content: @Composable () -> Unit) {
        ui.setContent {
            val density = LocalDensity.current.density
            CompositionLocalProvider(LocalDensity provides Density(density, scale)) {
                RiseTheme(dark = dark, dynamicColor = false, reduceMotion = true, content = content)
            }
        }
    }

    private fun reveal(text: String) {
        ui.onNode(hasScrollToIndexAction()).performScrollToNode(hasText(text))
    }

    @Test fun signInAtDoubleFontShowsExplicitPasswordToggleAndRecovery() {
        var opened = 0
        render(dark = true) {
            SignInScreen(AuthUiState(), SessionState.SignedOut(), {}, {}, {}, {}, { opened++ })
        }
        ui.onNodeWithContentDescription("Show password").performScrollTo().assertHeightIsAtLeast(48.dp).performClick()
        ui.onNodeWithContentDescription("Hide password").assertHasClickAction()
        ui.onNodeWithTag("go_recover").performScrollTo().assertIsDisplayed().performClick()
        ui.runOnIdle { assertEquals(1, opened) }
    }

    @Test fun membershipLossRemovesChatEntryEvenIfOldCircleIsPresent() {
        val circle = CircleView(id = circleId, name = "Walkers", memberCount = 2, capacity = 6,
            inviteGeneration = 1, version = 1, role = "member", leaderId = "leader", createdAt = now)
        var state by mutableStateOf(CirclesUiState(activeCircle = circle))
        var chat = 0
        render {
            CircleDetailScreen(circleId = circleId, state = state, safetyState = SafetyUiState(),
                onLoad = {}, onDecideRequest = { _, _, _ -> }, onRotateInput = {}, onRotateSubmit = {},
                onRemoveMember = { _, _ -> }, onOfferTransfer = { _, _ -> }, onLeave = {}, onDisband = {},
                onReport = { _, _, _ -> }, onBlock = {}, onOpenChat = { chat++ }, onBack = {})
        }
        reveal("Open chat")
        ui.onNodeWithText("Open chat").assertHeightIsAtLeast(48.dp).performClick()
        ui.runOnIdle {
            assertEquals(1, chat)
            state = state.copy(membershipLost = true)
        }
        ui.onNodeWithText("Open chat").assertDoesNotExist()
        ui.onNodeWithText("Walkers").assertDoesNotExist()
    }

    @Test fun targetedInboxIsPrivateUntilExplicitReadAndHidesOnDenial() {
        val data = InboxResponse(listOf(item), serverTime = now)
        var state by mutableStateOf(InboxUi(Outcome.Received(data)))
        var read: String? = null
        var opened: String? = null
        render(dark = true) {
            InboxScreen(state, id, {}, { read = it }, {}, { opened = it }, {})
        }
        reveal("Opened from notification")
        ui.runOnIdle { assertNull(read) }
        reveal("Open chat")
        ui.onNodeWithText("Open chat").performClick()
        ui.runOnIdle {
            assertEquals(circleId, opened)
            assertNull(read)
        }
        reveal("Mark as read")
        ui.onNodeWithText("Mark as read").assertHasClickAction().performClick()
        ui.runOnIdle {
            assertEquals(id, read)
            state = InboxUi(Outcome.Denied(403, Problem.FORBIDDEN))
        }
        ui.onNodeWithText("Circle update").assertDoesNotExist()
        ui.onNodeWithText("Mark as read").assertDoesNotExist()
    }

    @Test fun optInIsSeparateFromDevicePermissionAndPreservesQuietHours() {
        val choice = NotificationPrefItem("chat", false, true)
        var state by mutableStateOf(PreferencesUi(Outcome.Received(PreferencesResponse(listOf(choice), now))))
        var saved: NotificationPrefItem? = null
        render {
            PreferencesScreen(state, {}, { state = state.copy(edits = listOf(it)) },
                { saved = state.edits?.single() }, {}) { Text("Android alerts off") }
        }
        val push = "Chat · Push alerts"
        val quiet = "Chat · Quiet hours"
        ui.onNode(hasScrollToIndexAction()).performScrollToNode(hasContentDescription(quiet))
        ui.onNodeWithContentDescription(quiet).assertIsOn().assertIsNotEnabled()
        ui.onNode(hasScrollToIndexAction()).performScrollToNode(hasContentDescription(push))
        ui.onNodeWithContentDescription(push).assertIsOff().assertHeightIsAtLeast(48.dp).performClick()
        reveal("Android alerts off")
        ui.runOnIdle { assertNull(saved) }
        reveal("Save preferences")
        ui.onNodeWithText("Save preferences").performClick()
        ui.runOnIdle { assertEquals(choice.copy(pushEnabled = true), saved) }
    }

    private val message = MessageViewDto("m", circleId, MessageAuthorDto("friend", "Sam"),
        "Going for a walk", 1, ReactionCountsDto(heart = 1), "heart", now)

    @Composable
    private fun thread(
        state: ChatUiState, editor: ChatControls,
        edit: (String) -> Unit = {}, send: (String) -> Unit = {}, react: (String, String?) -> Unit = { _, _ -> }
    ) {
        ChatScreen("Walkers", "me", state, editor, RealtimeConnectionState.Disconnected,
            SafetyUiState(), {}, {}, edit, send, {}, {}, react, { _, _ -> }, {})
    }

    @Test fun pendingRetryAtDoubleFontDoesNotReplaceAnUnrelatedDraft() {
        val pending = PendingChatMessage("stable", "Original send")
        var editor by mutableStateOf(ChatControls(authorized = true))
        var sent: String? = null
        render(dark = true) {
            thread(ChatUiState(circleId, pending = listOf(pending)), editor,
                edit = { editor = editor.copy(draft = it) }, send = { sent = it })
        }
        ui.onNodeWithTag("chat_draft").performScrollTo().performTextInput("Separate draft")
        reveal("Retry send")
        ui.onNodeWithText("Retry send").performClick()
        ui.runOnIdle {
            assertEquals("Original send", sent)
            assertEquals("Separate draft", editor.draft)
        }
    }

    @Test fun anotherSendersMenuOffersReactionRemovalAndRevocationClearsEverything() {
        var control by mutableStateOf(ChatControls(draft = "Draft", authorized = true))
        var reaction: Pair<String, String?>? = null
        render(scale = 1f) {
            thread(ChatUiState(circleId, messages = listOf(message)), control,
                react = { id, kind -> reaction = id to kind })
        }
        reveal("Actions")
        ui.onNodeWithText("Actions").performClick()
        ui.onNodeWithText("Delete message").assertDoesNotExist()
        ui.onNodeWithText("Remove Heart").performScrollTo().performClick()
        ui.runOnIdle { assertEquals("m" to null, reaction) }
        ui.onNodeWithText("Actions").performClick()
        ui.onNodeWithText("Report message").performScrollTo().assertHasClickAction()
        ui.runOnIdle { control = ChatControls() }
        ui.onNodeWithText("Going for a walk").assertDoesNotExist()
        ui.onNodeWithText("Message actions").assertDoesNotExist()
        ui.onNodeWithTag("chat_draft").assertDoesNotExist()
    }
}
