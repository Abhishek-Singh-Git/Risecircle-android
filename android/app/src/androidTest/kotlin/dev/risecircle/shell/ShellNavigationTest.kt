package dev.risecircle.shell

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import dev.risecircle.shell.core.navigation.*
import dev.risecircle.shell.core.network.MeProfileResponse
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test

class ShellNavigationTest {
    @get:Rule val rule = createComposeRule()
    private val active = SessionState.Authenticated(
        MeProfileResponse("sample", "m@example.com", "M", "UTC", "active", "2026-12-01T00:00:00Z"),
        "session-example"
    )

    @Test fun restoringAndSignOutRemoveMemberContentImmediately() {
        var state by mutableStateOf<SessionState>(SessionState.Restoring)
        rule.setContent {
            CompositionLocalProvider(LocalSession provides state) {
                SessionGate { Text("Members only") }
            }
        }
        rule.onNodeWithText("Members only").assertDoesNotExist()
        rule.runOnIdle { state = active }
        rule.onNodeWithText("Members only").assertIsDisplayed()
        rule.runOnIdle { state = SessionState.SignedOut() }
        rule.onNodeWithText("Members only").assertDoesNotExist()
    }

    @Test fun fiveTypedTabsAtDoubleFontReturnToTodayWithoutDuplicates() {
        lateinit var nav: NavHostController
        rule.setContent {
            val density = LocalDensity.current.density
            CompositionLocalProvider(LocalDensity provides Density(density, 2f), LocalSession provides active) {
                RiseTheme(reduceMotion = true) {
                    val controller = rememberNavController()
                    SideEffect { nav = controller }
                    val entry by controller.currentBackStackEntryAsState()
                    Column(Modifier.fillMaxSize()) {
                        NavHost(controller, startDestination = Today, modifier = Modifier.weight(1f)) {
                            memberScreen<Today> { Text("Landing") }
                            memberScreen<CirclesHub> { Text("Memberships") }
                            memberScreen<ChooseChallengeCircle> { Text("Invitations") }
                            memberScreen<ChooseRankingsCircle> { Text("Standings") }
                            memberScreen<AuthProfile> { Text("Account") }
                        }
                        entry?.destination?.section()?.let { FloatingPillNav(it, controller::selectSection) }
                    }
                }
            }
        }
        for (tab in ShellTab.entries) {
            val node = rule.onNodeWithTag("tab_" + tab.name)
            node.assertHasClickAction().assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
                .assertContentDescriptionEquals(tab.name).performClick()
            node.assertIsSelected().performClick()
            rule.runOnIdle { assertEquals(tab, nav.currentDestination?.section()) }
        }
        rule.runOnIdle { assertTrue(nav.popBackStack()) }
        rule.onNodeWithText("Landing").assertIsDisplayed()
        rule.runOnIdle { assertNull(nav.previousBackStackEntry) }
    }
}
