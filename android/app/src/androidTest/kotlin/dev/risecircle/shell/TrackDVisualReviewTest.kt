package dev.risecircle.shell

import android.graphics.Bitmap
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Density
import androidx.test.platform.app.InstrumentationRegistry
import dev.risecircle.shell.core.network.CircleView
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.RiseTheme
import dev.risecircle.shell.feature.auth.AuthUiState
import dev.risecircle.shell.feature.auth.SignInScreen
import dev.risecircle.shell.feature.circles.CircleDetailScreen
import dev.risecircle.shell.feature.circles.CirclesUiState
import dev.risecircle.shell.feature.profile.deletion.DeletionImpactDto
import dev.risecircle.shell.feature.profile.deletion.DeletionReceiptDto
import dev.risecircle.shell.feature.profile.deletion.DeletionScreen
import dev.risecircle.shell.feature.profile.deletion.DeletionUiState
import dev.risecircle.shell.feature.profile.deletion.OwnedCircleBlockerDto
import dev.risecircle.shell.feature.rankings.RankingsResponseDto
import dev.risecircle.shell.feature.rankings.RankingsScreen
import dev.risecircle.shell.feature.rankings.RankingsUiState
import dev.risecircle.shell.feature.rankings.StandingEntryDto
import dev.risecircle.shell.feature.safety.SafetyUiState
import dev.risecircle.shell.feature.today.GoalInstanceDto
import dev.risecircle.shell.feature.today.TodayScreen
import dev.risecircle.shell.feature.today.TodayUiState
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/** Actual composables with test-only inputs. No session, real messages, passwords or receipt tokens. */
class TrackDVisualReviewTest {
    @get:Rule val ui = createComposeRule()

    private enum class Page(val title: String) {
        SignIn("Welcome back"), Today("Today"), Circle("Morning Club"), Rankings("Rankings"),
        Blocker("Delete account"), Receipt("Deletion receipt")
    }

    private data class Frame(val page: Page, val dark: Boolean, val scale: Int)

    @Test fun headingsFitBothThemesAndFontSizes() {
        val export = InstrumentationRegistry.getArguments().getString("riseReview") == "synthetic"
        if (export) {
            val cache = InstrumentationRegistry.getInstrumentation().targetContext.cacheDir
            ZipOutputStream(File(cache, "track-d-review.zip").outputStream().buffered()).use { review(it) }
        } else {
            review(null)
        }
    }

    private fun review(output: ZipOutputStream?) {
        var frame by mutableStateOf(Frame(Page.SignIn, false, 1))
        ui.setContent {
            val current = frame
            key(current) {
                val density = Density(LocalDensity.current.density, current.scale.toFloat())
                CompositionLocalProvider(LocalDensity provides density) {
                    RiseTheme(dark = current.dark, dynamicColor = false, reduceMotion = true) {
                        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                            Sample(current.page)
                        }
                    }
                }
            }
        }
        for (dark in listOf(false, true)) for (scale in 1..2) for (page in Page.entries) {
            ui.runOnIdle { frame = Frame(page, dark, scale) }
            val title = ui.onNodeWithText(page.title).assertIsDisplayed()
                .assert(SemanticsMatcher.keyIsDefined(SemanticsProperties.Heading))
            val layouts = mutableListOf<TextLayoutResult>()
            title.performSemanticsAction(SemanticsActions.GetTextLayoutResult) { get -> get(layouts) }
            assertTrue("Missing heading layout for $frame", layouts.isNotEmpty())
            for (layout in layouts) {
                assertTrue(
                    "Heading overflow for $frame: size=" + layout.size +
                        ", paragraph=" + layout.multiParagraph.width + "x" + layout.multiParagraph.height +
                        ", widthOverflow=" + layout.didOverflowWidth + ", heightOverflow=" + layout.didOverflowHeight,
                    !layout.hasVisualOverflow
                )
            }
            if (output != null) {
                val mode = if (dark) "dark" else "light"
                output.putNextEntry(ZipEntry("${page.name}-$mode-${scale}00.png"))
                val bitmap = ui.onRoot().captureToImage().asAndroidBitmap()
                check(bitmap.compress(Bitmap.CompressFormat.PNG, 100, output))
                output.closeEntry()
            }
            // Scroll only after exporting the initial viewport.
            if (page == Page.Circle || page == Page.Rankings) {
                val label = if (page == Page.Circle) "No member names to show right now."
                    else "Individual · selected"
                ui.onNode(hasScrollToIndexAction()).performScrollToNode(hasText(label))
                val row = ui.onNodeWithText(label).performScrollTo().assertIsDisplayed()
                if (page == Page.Rankings) row.assertIsSelected()
            }
        }
    }

    @Composable
    private fun Sample(page: Page) {
        val date = "2026-12-22"
        when (page) {
            Page.SignIn -> SignInScreen(AuthUiState(), SessionState.SignedOut(), {}, {}, {}, {}, {})
            Page.Today -> {
                val goal = GoalInstanceDto("instance", "goal", "Evening walk", date, 20, "minutes", 5, false)
                TodayScreen(TodayUiState(localDate = date, instances = listOf(goal)),
                    {}, { _, _ -> }, { _, _, _ -> }, {}, {}, {}, {}, {}, {}, {}, {})
            }
            Page.Circle -> {
                val circle = CircleView(id = "circle", name = page.title, memberCount = 2, capacity = 6,
                    inviteGeneration = 1, version = 1, role = "member", leaderId = "leader",
                    createdAt = "2026-12-22T00:00:00Z")
                CircleDetailScreen(circleId = circle.id, state = CirclesUiState(activeCircle = circle),
                    safetyState = SafetyUiState(), onLoad = {}, onDecideRequest = { _, _, _ -> },
                    onRotateInput = {}, onRotateSubmit = {}, onRemoveMember = { _, _ -> },
                    onOfferTransfer = { _, _ -> }, onLeave = {}, onDisband = {},
                    onReport = { _, _, _ -> }, onBlock = {}, onOpenChat = {}, onBack = {})
            }
            Page.Rankings -> {
                val board = RankingsResponseDto("circle", "2026-12-21", "w", 2, true,
                    entries = listOf(StandingEntryDto("me", 1, 10)))
                RankingsScreen(RankingsUiState("circle", rankings = board),
                    {}, {}, { _, _ -> }, {}, {}, actor = "me")
            }
            Page.Blocker, Page.Receipt -> {
                val state = if (page == Page.Blocker) {
                    val owner = OwnedCircleBlockerDto("circle", "Morning Club", 2)
                    DeletionUiState(impact = DeletionImpactDto(false, listOf(owner)))
                } else {
                    DeletionUiState(receipt = DeletionReceiptDto("sample", status = "pending",
                        expiresAt = "2027-01-01T00:00:00Z"))
                }
                DeletionScreen(state, {}, {}, {}, {}, {}, {}, {}, {})
            }
        }
    }
}
