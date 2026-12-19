package dev.risecircle.shell

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import dev.risecircle.shell.core.network.CircleJoinRequestItem
import dev.risecircle.shell.core.network.CircleView
import dev.risecircle.shell.core.network.MemberView
import dev.risecircle.shell.core.network.TransferOfferView
import dev.risecircle.shell.core.ui.RiseTheme
import dev.risecircle.shell.feature.circles.CirclesHubScreen
import dev.risecircle.shell.feature.circles.CirclesUiState
import dev.risecircle.shell.feature.circles.CircleDetailScreen
import dev.risecircle.shell.feature.safety.SafetyUiState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class CirclesUiTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val sampleCircle = CircleView(
        id = "11111111-1111-1111-1111-111111111111",
        name = "Morning Crew",
        capacity = 6,
        inviteGeneration = 1,
        leaderId = "22222222-2222-2222-2222-222222222222",
        role = "leader",
        memberCount = 2,
        version = 1,
        createdAt = "2026-12-14T00:00:00Z"
    )

    private fun scrollTo(label: String) {
        composeRule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText(label))
    }

    @Test
    fun circlesHubAndSafetyControlsRenderAndClearTransientSecrets() {
        var openedCircle: String? = null
        var openedBlocked = false
        val hub = mutableStateOf(CirclesUiState(circles = listOf(sampleCircle)))
        var submitted: Pair<String, String>? = null

        composeRule.setContent {
            RiseTheme {
                CirclesHubScreen(
                    state = hub.value,
                    onRefresh = {},
                    onCreateName = {},
                    onCreateCapacity = {},
                    onCreateSecret = {},
                    onCreateSubmit = {},
                    onJoinName = { hub.value = hub.value.copy(joinName = it) },
                    onJoinSecret = { hub.value = hub.value.copy(joinSecret = it) },
                    onJoinSubmit = { submitted = hub.value.joinName to hub.value.joinSecret },
                    onWithdrawRequest = {},
                    onAcceptTransfer = {},
                    onOpenCircle = { openedCircle = it },
                    onOpenBlocked = { openedBlocked = true },
                    onBack = {}
                )
            }
        }

        composeRule.onNodeWithText("Circles").assertIsDisplayed()
        composeRule.onNodeWithText("Morning Crew (2/6 · leader)").assertIsDisplayed()
        composeRule.onNodeWithText("Open circle").performClick()
        assertTrue(openedCircle == sampleCircle.id)

        scrollTo("Blocked people")
        composeRule.onNodeWithText("Blocked people").performClick()
        assertTrue(openedBlocked)

        composeRule.onNode(hasScrollToIndexAction()).performScrollToNode(hasTestTag("joinName"))
        composeRule.onNodeWithTag("joinName").performTextInput("Weekend crew")
        composeRule.onNode(hasScrollToIndexAction()).performScrollToNode(hasTestTag("joinSecret"))
        composeRule.onNodeWithTag("joinSecret").performTextInput("test-invite-only")
        scrollTo("Send join request")
        composeRule.onNodeWithText("Send join request").performClick()
        composeRule.runOnIdle {
            assertEquals("Weekend crew" to "test-invite-only", submitted)
        }
    }

    private val pending = CircleJoinRequestItem(
        id = "req", requesterId = "applicant", displayName = "Pending applicant",
        status = "pending", inviteGeneration = 1,
        expiresAt = "2026-12-20T00:00:00Z", createdAt = "2026-12-14T00:00:00Z"
    )

    private fun showDetail(
        state: CirclesUiState,
        decide: (String, String, String) -> Unit = { _, _, _ -> error("Unexpected decision") },
        back: () -> Unit = {}
    ) {
        composeRule.setContent {
            RiseTheme {
                CircleDetailScreen(
                    circleId = sampleCircle.id,
                    state = state,
                    safetyState = SafetyUiState(),
                    onLoad = {},
                    onDecideRequest = decide,
                    onRotateInput = {},
                    onRotateSubmit = {},
                    onRemoveMember = { _, _ -> },
                    onOfferTransfer = { _, _ -> },
                    onLeave = {},
                    onDisband = {},
                    onReport = { _, _, _ -> },
                    onBlock = {},
                    onBack = back
                )
            }
        }
    }

    @Test
    fun leaderCanApprovePendingRequest() {
        var decision: List<String>? = null
        showDetail(
            CirclesUiState(activeCircle = sampleCircle, circleRequests = listOf(pending)),
            decide = { circle, request, choice -> decision = listOf(circle, request, choice) }
        )
        scrollTo("Accept")
        composeRule.onNodeWithText("Accept").performClick()
        composeRule.runOnIdle { assertEquals(listOf(sampleCircle.id, pending.id, "accept"), decision) }
    }

    @Test
    fun fullCircleDisablesApproval() {
        showDetail(
            CirclesUiState(activeCircle = sampleCircle.copy(memberCount = 6), circleRequests = listOf(pending))
        )
        scrollTo("Full")
        composeRule.onNodeWithText("Full").assertIsNotEnabled()
    }

    @Test
    fun ordinaryMemberCannotModerateEvenWithStaleRequests() {
        val name = "A long circle name for our morning walkers"
        showDetail(
            CirclesUiState(
                activeCircle = sampleCircle.copy(name = name, role = "member"),
                circleRequests = listOf(pending)
            )
        )
        composeRule.onNodeWithText(name).assertIsDisplayed()
        composeRule.onNodeWithText("Pending applicant").assertDoesNotExist()
        composeRule.onNodeWithText("Accept").assertDoesNotExist()
        scrollTo("Leave circle")
        composeRule.onNodeWithText("Leave circle").assertIsDisplayed()
    }

    @Test
    fun lostMembershipHidesStaleRosterAndExits() {
        var exits = 0
        showDetail(
            CirclesUiState(
                activeCircle = sampleCircle,
                membershipLost = true,
                members = listOf(MemberView("u", "Private name", "member", "2026-12-14T00:00:00Z")),
                circleRequests = listOf(pending)
            ),
            back = { exits++ }
        )
        composeRule.onNodeWithText("Private name (member)").assertDoesNotExist()
        composeRule.onNodeWithText("Pending applicant").assertDoesNotExist()
        composeRule.runOnIdle { assertEquals(1, exits) }
    }

    // Alternate two UI fixtures. The server and authenticated sessions are not part of this test.
    @Test
    fun joinApproveTransferAndLeaveAcrossRoleFixtures() {
        val circleId = sampleCircle.id
        val applicant = MemberView(pending.requesterId, "Sam", "member", pending.createdAt)
        val offer = TransferOfferView(
            "offer", circleId, sampleCircle.leaderId, applicant.principalId,
            "pending", pending.expiresAt, pending.createdAt
        )
        val hub = mutableStateOf(CirclesUiState())
        val detail = mutableStateOf<CirclesUiState?>(null)
        var left = false
        composeRule.setContent {
            RiseTheme {
                val current = detail.value
                if (current == null) {
                    CirclesHubScreen(
                        state = hub.value, onRefresh = {}, onCreateName = {}, onCreateCapacity = {},
                        onCreateSecret = {}, onCreateSubmit = {},
                        onJoinName = { hub.value = hub.value.copy(joinName = it) },
                        onJoinSecret = { hub.value = hub.value.copy(joinSecret = it) },
                        onJoinSubmit = {
                            assertEquals(sampleCircle.name, hub.value.joinName)
                            assertEquals("fixture-secret", hub.value.joinSecret)
                            hub.value = CirclesUiState()
                            detail.value = CirclesUiState(
                                activeCircle = sampleCircle.copy(memberCount = 1),
                                circleRequests = listOf(pending)
                            )
                        },
                        onWithdrawRequest = {},
                        onAcceptTransfer = { id ->
                            assertEquals(offer.id, id)
                            detail.value = CirclesUiState(
                                activeCircle = sampleCircle.copy(role = "member", leaderId = applicant.principalId)
                            )
                        },
                        onOpenCircle = {}, onOpenBlocked = {}, onBack = {}
                    )
                } else {
                    CircleDetailScreen(
                        circleId = circleId, state = current, safetyState = SafetyUiState(), onLoad = {},
                        onDecideRequest = { id, req, choice ->
                            assertEquals(listOf(circleId, pending.id, "accept"), listOf(id, req, choice))
                            detail.value = CirclesUiState(activeCircle = sampleCircle, members = listOf(applicant))
                        },
                        onOfferTransfer = { id, successor ->
                            assertEquals(circleId, id)
                            assertEquals(applicant.principalId, successor)
                            hub.value = CirclesUiState(myTransfers = listOf(offer))
                            detail.value = null
                        },
                        onLeave = { id ->
                            assertEquals(circleId, id)
                            left = true
                            detail.value = null
                            hub.value = CirclesUiState()
                        },
                        onRotateInput = {}, onRotateSubmit = {}, onRemoveMember = { _, _ -> },
                        onDisband = {}, onReport = { _, _, _ -> }, onBlock = {}, onBack = {}
                    )
                }
            }
        }
        for ((tag, value) in listOf("joinName" to sampleCircle.name, "joinSecret" to "fixture-secret")) {
            composeRule.onNode(hasScrollToIndexAction()).performScrollToNode(hasTestTag(tag))
            composeRule.onNodeWithTag(tag).performTextInput(value)
        }
        fun click(label: String) {
            scrollTo(label)
            composeRule.onNodeWithText(label).performClick()
        }
        click("Send join request")
        click("Accept")
        click("Transfer")
        composeRule.onNodeWithText("Transfer leadership to Sam?").assertIsDisplayed()
        composeRule.onNodeWithText("Confirm").performClick()
        click("Accept leadership")
        click("Leave circle")
        composeRule.onNodeWithText("Confirm").performClick()
        composeRule.onNodeWithText("No active circles yet.").assertIsDisplayed()
        composeRule.runOnIdle { assertTrue(left) }
    }
}
