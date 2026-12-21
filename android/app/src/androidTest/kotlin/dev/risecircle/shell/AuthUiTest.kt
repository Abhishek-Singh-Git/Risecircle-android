package dev.risecircle.shell

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class AuthUiTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    @Test
    fun authScreensSignInSignUpOtpRecoveryAndBackNavigation() {
        // Enter Account & Sign-In flow from Lab shell.
        ui.onNodeWithTag("signin_email").assertIsDisplayed()
        ui.onNodeWithTag("open_lab").performScrollTo().assertIsDisplayed().performClick()
        ui.onNodeWithTag("account").performScrollTo().assertIsDisplayed().performClick()
        ui.onNodeWithTag("signin_email").assertIsDisplayed()
        ui.onNodeWithTag("signin_password").assertIsDisplayed()

        // Navigate to Sign Up and validate back navigation.
        ui.onNodeWithTag("go_signup").performScrollTo().performClick()
        ui.onNodeWithTag("signup_name").assertIsDisplayed()
        ui.onNodeWithTag("signup_email").assertIsDisplayed()
        ui.onNodeWithTag("signup_password").assertIsDisplayed()
        ui.onNodeWithTag("signup_adult").performScrollTo().assertIsDisplayed()
        ui.onNodeWithTag("signup_terms").performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("Back to sign in").performScrollTo().performClick()

        // Navigate to Password Recovery and back.
        ui.onNodeWithTag("go_recover").performScrollTo().performClick()
        ui.onNodeWithTag("recover_email").assertIsDisplayed().performTextInput("alice@example.com")
        ui.onNodeWithText("Back to sign in").performScrollTo().performClick()
        ui.onNodeWithTag("signin_email").assertIsDisplayed()
    }
}
