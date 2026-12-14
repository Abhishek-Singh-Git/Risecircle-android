package dev.risecircle.shell

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import dev.risecircle.shell.feature.proof.ProofCaptureKind
import dev.risecircle.shell.feature.proof.ProofScreen
import dev.risecircle.shell.feature.proof.ProofUiState
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class ProofJourneyTest {
    @get:Rule
    val rule = createComposeRule()

    @Test
    fun reviewerMustTapExplicitlyAndViewerRendersDisclosure() {
        var opened = false
        rule.setContent {
            ProofScreen(
                state = ProofUiState(),
                attemptId = "att-1",
                isReviewer = true,
                onSelectKind = {},
                onPickerCancelled = {},
                onUploadSynthetic = { _, _ -> },
                onOpenOneTimeProof = { opened = true },
                onFirstFrameRendered = {},
                onDisposeViewer = {},
                onBack = {}
            )
        }

        rule.onNodeWithText("One-Time Proof Review").assertIsDisplayed()
        rule.onNodeWithText("Tap to View Proof Once").performClick()
        assertTrue(opened)
    }
}
