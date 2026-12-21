package dev.risecircle.shell

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import dev.risecircle.shell.core.network.MeProfileResponse
import dev.risecircle.shell.feature.auth.ProfileScreen
import dev.risecircle.shell.feature.profile.deletion.DeletionImpactDto
import dev.risecircle.shell.feature.profile.deletion.DeletionReceiptDto
import dev.risecircle.shell.feature.profile.deletion.DeletionScreen
import dev.risecircle.shell.feature.profile.deletion.DeletionUiState
import dev.risecircle.shell.feature.profile.deletion.OwnedCircleBlockerDto
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class DeletionJourneyTest {
    @get:Rule
    val rule = createComposeRule()

    @Test
    fun profileExposesDeleteAccountEntry() {
        var opened = 0
        rule.setContent {
            ProfileScreen(
                profile = MeProfileResponse(
                    id = "u1",
                    email = "alex@example.com",
                    displayName = "Alex",
                    zone = "UTC",
                    state = "active",
                    createdAt = "2026-12-01T00:00:00Z"
                ),
                busy = false,
                onLogout = {},
                onLogoutAll = {},
                onOpenDeleteAccount = { opened += 1 }
            )
        }
        rule.onNodeWithTag("open_delete_account").performScrollTo().assertIsDisplayed().performClick()
        assertEquals(1, opened)
    }

    @Test
    fun ownedCircleBlockerShowsManageLinkAndDisablesDelete() {
        var managedCircle: String? = null
        rule.setContent {
            DeletionScreen(
                state = DeletionUiState(
                    impact = DeletionImpactDto(
                        canDelete = false,
                        ownedCircles = listOf(
                            OwnedCircleBlockerDto(
                                circleId = "cir-1",
                                name = "Morning Crew",
                                memberCount = 3
                            )
                        )
                    )
                ),
                onRetryImpact = {},
                onOpenCircle = { managedCircle = it },
                onPassword = {},
                onConfirmToggle = {},
                onSubmitDeletion = {},
                onCheckStatus = {},
                onDoneAfterAccepted = {},
                onBack = {}
            )
        }
        rule.onNodeWithText("Transfer or disband these circles first").assertIsDisplayed()
        rule.onNodeWithTag("deletion_submit").performScrollTo().assertIsNotEnabled()
        rule.onNodeWithTag("blocker_circle_cir-1").performScrollTo().performClick()
        assertEquals("cir-1", managedCircle)
    }

    @Test
    fun deleteButtonRequiresPasswordAndIrreversibleCheckbox() {
        rule.setContent {
            DeletionScreen(
                state = DeletionUiState(
                    impact = DeletionImpactDto(canDelete = true, ownedCircles = emptyList()),
                    password = "CorrectHorseBatteryStaple99!",
                    confirmedIrreversible = false
                ),
                onRetryImpact = {},
                onOpenCircle = {},
                onPassword = {},
                onConfirmToggle = {},
                onSubmitDeletion = {},
                onCheckStatus = {},
                onDoneAfterAccepted = {},
                onBack = {}
            )
        }
        rule.onNodeWithTag("deletion_submit").performScrollTo().assertIsNotEnabled()
    }

    @Test
    fun receiptStateShowsTokenAndCheckStatusAction() {
        var checked = 0
        rule.setContent {
            DeletionScreen(
                state = DeletionUiState(
                    receipt = DeletionReceiptDto(
                        requestId = "req-1",
                        receiptToken = "receipt-token-xyz-123456",
                        status = "pending",
                        completedAt = null,
                        expiresAt = "2026-12-28T00:00:00Z"
                    )
                ),
                onRetryImpact = {},
                onOpenCircle = {},
                onPassword = {},
                onConfirmToggle = {},
                onSubmitDeletion = {},
                onCheckStatus = { checked += 1 },
                onDoneAfterAccepted = {},
                onBack = {}
            )
        }
        rule.onNodeWithTag("deletion_status").assertIsDisplayed()
        rule.onNodeWithTag("deletion_receipt_token").assertIsDisplayed()
        rule.onNodeWithTag("deletion_check_status").performScrollTo().performClick()
        assertEquals(1, checked)
    }

    @Test
    fun offlineErrorNeverClaimsDeleted() {
        rule.setContent {
            DeletionScreen(
                state = DeletionUiState(
                    impact = DeletionImpactDto(canDelete = true, ownedCircles = emptyList()),
                    error = "Offline or server unavailable. Your account was NOT deleted. Reconnect and try again."
                ),
                onRetryImpact = {},
                onOpenCircle = {},
                onPassword = {},
                onConfirmToggle = {},
                onSubmitDeletion = {},
                onCheckStatus = {},
                onDoneAfterAccepted = {},
                onBack = {}
            )
        }
        rule.onNodeWithTag("deletion_error").assertIsDisplayed()
        rule.onNodeWithText("Offline or server unavailable. Your account was NOT deleted. Reconnect and try again.")
            .assertIsDisplayed()
    }
}
