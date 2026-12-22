package dev.risecircle.shell.core.navigation

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavDestination
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.NavHostController
import dev.risecircle.shell.R
import dev.risecircle.shell.core.ui.CircleMark
import dev.risecircle.shell.core.ui.FirstReveal
import dev.risecircle.shell.core.ui.Landscape
import dev.risecircle.shell.core.ui.LoadingRows
import dev.risecircle.shell.core.ui.LocalReduceMotion
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.ShellTab
import dev.risecircle.shell.feature.circles.CirclesViewModel
import kotlinx.serialization.Serializable

@Serializable internal data object Today
@Serializable internal data object ChooseChallengeCircle
@Serializable internal data object ChooseRankingsCircle

internal fun NavDestination.section(): ShellTab? = when {
    hasRoute<Today>() -> ShellTab.Today
    hasRoute<CirclesHub>() -> ShellTab.Circles
    hasRoute<ChooseChallengeCircle>() -> ShellTab.Challenges
    hasRoute<ChooseRankingsCircle>() -> ShellTab.Rankings
    hasRoute<AuthProfile>() -> ShellTab.Profile
    else -> null
}

internal fun NavDestination.isPublicEntry(): Boolean =
    hasRoute<AuthSignIn>() || hasRoute<AuthSignUp>() || hasRoute<AuthVerifyOtp>() ||
        hasRoute<AuthRecoverRequest>() || hasRoute<AuthRecoverVerify>() || hasRoute<AuthRecoverConfirm>()

internal fun NavHostController.selectSection(tab: ShellTab) {
    val route: Any = when (tab) {
        ShellTab.Today -> Today
        ShellTab.Circles -> CirclesHub
        ShellTab.Challenges -> ChooseChallengeCircle
        ShellTab.Rankings -> ChooseRankingsCircle
        ShellTab.Profile -> AuthProfile
    }
    navigate(route) {
        // Do not save private rosters or draft-bearing stacks for later sessions.
        popUpTo<Today> { inclusive = false }
        launchSingleTop = true
    }
}

internal fun NavHostController.replaceStack(route: Any) {
    navigate(route) {
        popUpTo(graph.id) { inclusive = true }
        launchSingleTop = true
    }
}

@Composable
internal fun TodayLanding(openCircles: () -> Unit, openInbox: () -> Unit) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        LazyColumn(Modifier.safeDrawingPadding(), contentPadding = PaddingValues(RiseSpace.margin),
            verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
            item("today") {
                CircleMark()
                Text(stringResource(R.string.today), Modifier.padding(top = RiseSpace.gap).semantics { heading() },
                    style = MaterialTheme.typography.headlineLarge)
            }
            item("welcome") {
                Landscape(R.drawable.rise_day, stringResource(R.string.today_eyebrow),
                    stringResource(R.string.today_title), stringResource(R.string.today_detail))
            }
            item("circles") { PrimaryAction(stringResource(R.string.open_circles), openCircles) }
            item("inbox") { PageLink("Inbox", openInbox, "Private updates from your circles") }
        }
    }
}

// The shell selects an existing membership. Feature data stays in its destination.
@Composable
internal fun CircleChooser(
    tab: ShellTab,
    choose: (String) -> Unit,
    openCircles: () -> Unit,
    history: (() -> Unit)? = null
) {
    val model: CirclesViewModel = hiltViewModel()
    val ui by model.ui.collectAsStateWithLifecycle()
    var requested by remember { mutableStateOf(false) }
    LaunchedEffect(model) {
        model.refreshHub()
        requested = true
    }
    val reduced = LocalReduceMotion.current
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        PullToRefreshBox(isRefreshing = requested && ui.busy && ui.circles.isNotEmpty(),
            onRefresh = model::refreshHub, modifier = Modifier.safeDrawingPadding()) {
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(RiseSpace.margin),
                verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                item("heading") {
                    Text(stringResource(tab.label), Modifier.semantics { heading() },
                        style = MaterialTheme.typography.headlineLarge)
                    Text(stringResource(R.string.choose_circle), style = MaterialTheme.typography.bodyLarge)
                }
                when {
                    !requested || ui.busy -> item("loading") {
                        Text(stringResource(R.string.shell_loading), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                        LoadingRows()
                    }
                    ui.error != null || ui.membershipLost -> item("error") {
                        Text(ui.error ?: stringResource(R.string.no_access),
                            Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                        PrimaryAction(stringResource(R.string.try_again), model::refreshHub)
                    }
                    ui.circles.isEmpty() -> item("empty") {
                        Text(stringResource(R.string.empty_circles))
                        PrimaryAction(stringResource(R.string.open_circles), openCircles)
                    }
                    else -> {
                        itemsIndexed(ui.circles, key = { _, circle -> circle.id }) { index, circle ->
                            FirstReveal(index) {
                                val placement = if (reduced) Modifier else Modifier.animateItem()
                                TextButton(onClick = { choose(circle.id) },
                                    modifier = placement.fillMaxWidth().heightIn(min = RiseSpace.target)) {
                                    Text(circle.name, Modifier.weight(1f), style = MaterialTheme.typography.titleLarge)
                                }
                                HorizontalDivider()
                            }
                        }
                        item("refresh") {
                            TextButton(onClick = model::refreshHub) { Text(stringResource(R.string.refresh_circles)) }
                        }
                    }
                }
                if (history != null) item("history") {
                    OutlinedButton(onClick = history) { Text(stringResource(R.string.open_history)) }
                }
            }
        }
    }
}
