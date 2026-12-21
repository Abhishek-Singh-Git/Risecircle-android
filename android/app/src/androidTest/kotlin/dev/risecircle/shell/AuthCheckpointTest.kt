package dev.risecircle.shell

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.ext.junit.runners.AndroidJUnit4
import dev.risecircle.shell.core.session.KeystoreRefreshVault
import dev.risecircle.shell.core.session.SessionState
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class AuthCheckpointTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    @Test
    fun restoreAfterKillRejectsLoggedOutProtectedState() {
        // Seed Keystore refresh material, clear on logout, recreate activity, verify signed-out UI.
        val vault = KeystoreRefreshVault(
            ui.activity.applicationContext,
            object : dev.risecircle.shell.core.concurrency.AppDispatchers {
                override val main = kotlinx.coroutines.Dispatchers.Default
                override val io = kotlinx.coroutines.Dispatchers.IO
                override val default = kotlinx.coroutines.Dispatchers.Default
            }
        )
        runBlocking {
            vault.saveRefreshToken("checkpoint-refresh-secret")
            assertEquals("checkpoint-refresh-secret", vault.readRefreshToken())
            vault.clearRefreshToken()
            vault.setPendingRemoteLogout(true)
            assertNull(vault.readRefreshToken())
        }
        ui.activityRule.scenario.recreate()
        ui.waitForIdle()
        ui.onNodeWithTag("signin_email").assertIsDisplayed()
        ui.onNodeWithTag("open_lab").performScrollTo().assertIsDisplayed().performClick()
        ui.onNodeWithTag("account").performScrollTo().assertIsDisplayed().performClick()
        ui.onNodeWithTag("signin_email").assertIsDisplayed()
        assertEquals(0, ui.onAllNodesWithTag("profile_name").fetchSemanticsNodes().size)
        assertEquals(0, ui.activity.mainThreadViolations.get())
        runBlocking { vault.setPendingRemoteLogout(false) }
    }

    @Test
    fun protectedDeepLinkBlockedWhenSignedOut() {
        ui.onNodeWithTag("signin_email").assertIsDisplayed()
        ui.onNodeWithTag("open_lab").performScrollTo().assertIsDisplayed().performClick()
        ui.onNodeWithTag("account").performScrollTo().assertIsDisplayed().performClick()
        ui.onNodeWithTag("signin_email").assertIsDisplayed()
        ui.onNodeWithTag("signin_password").assertIsDisplayed()
        assertTrue(ui.onAllNodesWithTag("profile_name").fetchSemanticsNodes().isEmpty())
        assertEquals(0, ui.activity.mainThreadViolations.get())
    }
}
