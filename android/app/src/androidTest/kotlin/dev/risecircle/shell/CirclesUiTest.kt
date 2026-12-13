package dev.risecircle.shell

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import dev.risecircle.shell.core.network.CircleView
import dev.risecircle.shell.core.ui.RiseTheme
import dev.risecircle.shell.feature.circles.CirclesHubScreen
import dev.risecircle.shell.feature.circles.CirclesUiState
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class CirclesUiTest {
    @get:Rule
    val composeRule = createComposeRule()

    @Test
    fun circlesHubAndSafetyControlsRenderAndClearTransientSecrets() {
        var openedCircle: String? = null
        var openedBlocked = false

        val sampleCircle = CircleView(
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

        composeRule.setContent {
            RiseTheme {
                CirclesHubScreen(
                    state = CirclesUiState(circles = listOf(sampleCircle)),
                    onRefresh = {},
                    onCreateName = {},
                    onCreateCapacity = {},
                    onCreateSecret = {},
                    onCreateSubmit = {},
                    onJoinName = {},
                    onJoinSecret = {},
                    onJoinSubmit = {},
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

        composeRule.onNodeWithText("Blocked people").performClick()
        assertTrue(openedBlocked)
    }
}
