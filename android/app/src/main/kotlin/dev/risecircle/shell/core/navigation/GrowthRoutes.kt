package dev.risecircle.shell.core.navigation

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavGraphBuilder
import androidx.navigation.NavHostController
import androidx.navigation.toRoute
import dev.risecircle.shell.core.concurrency.Clock
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.LocalReduceMotion
import dev.risecircle.shell.core.ui.ShellTab
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.feature.circles.CirclesUiState
import dev.risecircle.shell.feature.circles.CirclesViewModel
import dev.risecircle.shell.feature.consent.ConsentScreen
import dev.risecircle.shell.feature.consent.ConsentViewModel
import dev.risecircle.shell.feature.goals.GoalHistoryScreen
import dev.risecircle.shell.feature.goals.GoalsScreen
import dev.risecircle.shell.feature.goals.GoalsViewModel
import dev.risecircle.shell.feature.goals.HistoryViewModel
import dev.risecircle.shell.feature.partners.PartnersScreen
import dev.risecircle.shell.feature.partners.PartnersViewModel
import dev.risecircle.shell.feature.recovery.RecoveryScreen
import dev.risecircle.shell.feature.recovery.RecoveryState
import dev.risecircle.shell.feature.recovery.RecoveryViewModel
import dev.risecircle.shell.feature.support.SupportScreen
import dev.risecircle.shell.feature.support.SupportViewModel
import dev.risecircle.shell.feature.support.canNudge
import dev.risecircle.shell.feature.today.TodayScreen
import dev.risecircle.shell.feature.today.TodayViewModel
import dev.risecircle.shell.feature.wellbeing.WellbeingScreen
import dev.risecircle.shell.feature.wellbeing.WellbeingViewModel
import dev.risecircle.shell.feature.wellbeing.intervention.BudgetScreen
import dev.risecircle.shell.feature.wellbeing.intervention.InterventionViewModel
import kotlinx.coroutines.delay
import kotlinx.serialization.Serializable

@Serializable internal data object GoalsRoute
@Serializable internal data class HistoryRoute(val goalId: String)
@Serializable internal data object WellbeingRoute
@Serializable internal data object BudgetRoute
@Serializable internal data class ConsentRoute(val circleId: String)
@Serializable internal data class PartnersRoute(val circleId: String)

internal fun NavGraphBuilder.growthRoutes(nav: NavHostController, clock: Clock) {
    val back: () -> Unit = { nav.popBackStack() }
    val recovery: () -> Unit = { nav.navigate(RecoveryRoute) { launchSingleTop = true } }
    memberScreen<Today> { entry ->
        val model: TodayViewModel = hiltViewModel(entry)
        val state by model.uiState.collectAsStateWithLifecycle()
        LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { model.refresh() }
        LaunchedEffect(entry, model) {
            entry.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { model.observePending() }
        }
        TodayScreen(state, model::refresh, model::logAmount, model::editLog, model::deleteLog,
            model::discardPending, model::retry,
            goals = { nav.navigate(GoalsRoute) { launchSingleTop = true } },
            wellbeing = { nav.navigate(WellbeingRoute) { launchSingleTop = true } },
            recovery = recovery, circles = { nav.selectSection(ShellTab.Circles) },
            inbox = { nav.navigate(InboxRoute()) { launchSingleTop = true } })
    }
    memberScreen<GoalsRoute> { entry ->
        val model: GoalsViewModel = hiltViewModel(entry)
        val state by model.uiState.collectAsStateWithLifecycle()
        LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { model.refresh() }
        GoalsScreen(state, model::refresh, model::create, model::update, model::delete, back) { id ->
            nav.navigate(HistoryRoute(id)) { launchSingleTop = true }
        }
    }
    memberScreen<HistoryRoute> { entry ->
        val id = entry.toRoute<HistoryRoute>().goalId
        val model: HistoryViewModel = hiltViewModel(entry)
        val state by model.state.collectAsStateWithLifecycle()
        LifecycleResumeEffect(id) {
            model.load(id)
            onPauseOrDispose { model.hide() }
        }
        GoalHistoryScreen(state, { model.load(id) }, recovery, model::dismiss, back)
    }
    memberScreen<SupportJourney> { entry ->
        val id = entry.toRoute<SupportJourney>().circleId
        WithRoster(entry, id, back) { roster, actor ->
            val model: SupportViewModel = hiltViewModel(entry)
            val consent: ConsentViewModel = hiltViewModel(entry)
            val state by model.uiState.collectAsStateWithLifecycle()
            val grants by consent.uiState.collectAsStateWithLifecycle()
            LaunchedEffect(entry, consent) {
                entry.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { consent.observeWithdrawals() }
            }
            val reload: () -> Unit = { consent.refresh(); model.refresh() }
            LifecycleResumeEffect(id) {
                reload()
                onPauseOrDispose { model.hide(); consent.hide() }
            }
            SupportScreen(roster.activeCircle!!.name, id, actor, roster.members, state, grants, clock.now(),
                send = { contractId, text, version ->
                    val current = consent.uiState.value
                    val valid = current.contracts.any {
                        it.id == contractId && it.circleId == id && it.version == version.toLong() &&
                            it.canNudge(actor, current.pendingRevocations, clock.now())
                    }
                    if (valid && !current.loading) model.sendNudge(contractId, text, version)
                    else reload()
                }, withdraw = consent::revoke,
                agreements = { nav.navigate(ConsentRoute(id)) { launchSingleTop = true } },
                partners = { nav.navigate(PartnersRoute(id)) { launchSingleTop = true } },
                refresh = reload, back = back)
        }
    }
    memberScreen<ConsentRoute> { entry ->
        val id = entry.toRoute<ConsentRoute>().circleId
        WithRoster(entry, id, back) { roster, actor ->
            val model: ConsentViewModel = hiltViewModel(entry)
            val state by model.uiState.collectAsStateWithLifecycle()
            LaunchedEffect(entry, model) {
                entry.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { model.observeWithdrawals() }
            }
            LifecycleResumeEffect(id) {
                model.refresh()
                onPauseOrDispose { model.hide() }
            }
            ConsentScreen(id, roster.activeCircle!!.name, actor, roster.members, state, model, clock, back)
        }
    }
    memberScreen<PartnersRoute> { entry ->
        val id = entry.toRoute<PartnersRoute>().circleId
        WithRoster(entry, id, back) { roster, actor ->
            val model: PartnersViewModel = hiltViewModel(entry)
            val state by model.uiState.collectAsStateWithLifecycle()
            LifecycleResumeEffect(id) {
                model.refresh()
                onPauseOrDispose { model.hide() }
            }
            PartnersScreen(roster.activeCircle!!.name, id, actor, roster.members, state.localDate,
                state, model::setAvailability, model::refresh, back)
        }
    }
    memberScreen<WellbeingRoute> { entry ->
        val model: WellbeingViewModel = hiltViewModel(entry)
        val state by model.uiState.collectAsStateWithLifecycle()
        LifecycleResumeEffect(model) {
            model.onResumeCheck()
            onPauseOrDispose { model.hide() }
        }
        WellbeingScreen(state, model::acceptDisclosureAndOpenSettings, model::refreshNow, back = back,
            recovery = recovery, controls = { nav.navigate(BudgetRoute) { launchSingleTop = true } },
            dismiss = model::dismissOffer, saveThreshold = model::saveThreshold)
    }
    memberScreen<BudgetRoute> { entry ->
        val model: InterventionViewModel = hiltViewModel(entry)
        val consent: ConsentViewModel = hiltViewModel(entry)
        val rules by model.uiState.collectAsStateWithLifecycle()
        val privacy by consent.uiState.collectAsStateWithLifecycle()
        BudgetScreen(rules, privacy, model::saveBudgets, consent::updateHiddenApps, back)
    }
    memberScreen<RecoveryRoute> { entry ->
        val model: RecoveryViewModel = hiltViewModel(entry)
        val state by model.state.collectAsStateWithLifecycle()
        val loaded by model.loaded.collectAsStateWithLifecycle()
        val error by model.error.collectAsStateWithLifecycle()
        val reduced = LocalReduceMotion.current
        val lifecycle = LocalLifecycleOwner.current.lifecycle
        val running = when (val timer = state) {
            is RecoveryState.Breathing -> timer.pausedElapsedMs == null
            is RecoveryState.FocusTimer -> !timer.paused
            else -> false
        }
        LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { model.load(reduced) }
        LaunchedEffect(lifecycle, running) {
            if (running) lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                while (true) { model.tick(); delay(250L) }
            }
        }
        if (!loaded) JournalPage("Breathing & focus", null, back) {
            loadNotice(error == null, error, { model.load(reduced) })
        } else {
            RecoveryScreen(state, null, { model.breathe(reduced) }, model::focus,
                model::pauseOrResume, model::cancel, model::clearWarning, back, warning = error)
        }
    }
}

@Composable
internal fun WithRoster(
    entry: NavBackStackEntry, id: String, back: () -> Unit,
    content: @Composable (CirclesUiState, String) -> Unit
) {
    val actor = (LocalSession.current as? SessionState.Authenticated)?.profile?.id ?: return
    val model: CirclesViewModel = hiltViewModel(entry)
    val state by model.ui.collectAsStateWithLifecycle()
    LifecycleResumeEffect(id) {
        model.openCircle(id)
        onPauseOrDispose { model.pauseDetail() }
    }
    if (state.activeCircle?.id == id && !state.membershipLost && !state.busy && state.error == null) {
        content(state, actor)
    } else JournalPage("Your circle", null, back) {
        loadNotice(state.busy || (state.error == null && !state.membershipLost),
            state.error ?: "Membership unavailable.".takeIf { state.membershipLost },
            { model.consumeMembershipLost(); model.openCircle(id) })
    }
}
