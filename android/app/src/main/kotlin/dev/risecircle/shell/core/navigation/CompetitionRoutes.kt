package dev.risecircle.shell.core.navigation

import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.navigation.NavGraphBuilder
import androidx.navigation.NavHostController
import androidx.navigation.toRoute
import dev.risecircle.shell.core.concurrency.Clock
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.feature.challenges.ChallengesScreen
import dev.risecircle.shell.feature.challenges.ChallengesViewModel
import dev.risecircle.shell.feature.challenges.history.ChallengeHistoryScreen
import dev.risecircle.shell.feature.disputes.DisputesScreen
import dev.risecircle.shell.feature.disputes.DisputesViewModel
import dev.risecircle.shell.feature.proof.ProofScreen
import dev.risecircle.shell.feature.proof.ProofViewModel
import dev.risecircle.shell.feature.rankings.RankingsScreen
import dev.risecircle.shell.feature.rankings.RankingsViewModel
import dev.risecircle.shell.feature.rituals.PlanRitual
import dev.risecircle.shell.feature.rituals.RitualsScreen
import dev.risecircle.shell.feature.rituals.RitualsViewModel
import dev.risecircle.shell.feature.safety.SafetyViewModel
import kotlinx.coroutines.delay

internal fun NavGraphBuilder.competitionRoutes(nav: NavHostController, clock: Clock) {
    val back: () -> Unit = { nav.popBackStack() }
    val appeal: (String) -> Unit = { nav.navigate(DisputeRoute(it)) { launchSingleTop = true } }

    memberScreen<ChallengesRoute> { entry ->
        val circle = entry.toRoute<ChallengesRoute>().circleId
        val actor = (LocalSession.current as? SessionState.Authenticated)?.profile?.id ?: return@memberScreen
        val model: ChallengesViewModel = hiltViewModel(entry)
        val safety: SafetyViewModel = hiltViewModel(entry)
        val state by model.ui.collectAsStateWithLifecycle()
        val protection by safety.ui.collectAsStateWithLifecycle()
        LifecycleResumeEffect(circle, actor) {
            model.enter(actor)
            safety.refreshBlocks()
            onPauseOrDispose { model.hide() }
        }
        val lifecycle = LocalLifecycleOwner.current.lifecycle
        LaunchedEffect(lifecycle, model) {
            lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                while (true) { delay(1000); model.tick() }
            }
        }
        var reporting by remember(circle, actor) { mutableStateOf<String?>(null) }
        reporting?.let { id ->
            val name = state.people[id] ?: return@let
            AlertDialog(onDismissRequest = { reporting = null },
                title = { Text("Reporting options for $name") },
                text = { Text("Direct reports for a person aren’t available. You can block this member here. To report a circle issue, open the circle and choose Report circle. No report has been sent.") },
                confirmButton = {
                    TextButton(onClick = {
                        reporting = null
                        nav.navigate(CircleDetail(circle)) { launchSingleTop = true }
                    }) { Text("Open circle") }
                },
                dismissButton = { TextButton(onClick = { reporting = null }) { Text("Close") } })
        }
        ChallengesScreen(state, circle, state.people.toList(), state.goals.toList(),
            { model.remainingSeconds(it) }, { text, stakes, hours, mode ->
                model.updateDraft(text, stakes, hours, mode)
            }, model::toggleParticipant, model::selectGoal, model::createChallenge, model::decideAttempt,
            { reporting = it }, safety::block, back, actor = actor,
            refresh = model::refreshChallenges, onProof = { id, reviewer ->
                state.activeAttempts.singleOrNull { it.attemptId == id }?.let {
                    nav.navigate(ProofRoute(id, reviewer, it.version)) { launchSingleTop = true }
                }
            }, onAppeal = appeal, onRule = { unit, amount -> model.updateDraft(logUnit = unit, logTarget = amount) },
            safetyMessage = protection.error ?: protection.notice, hidden = protection.hiddenTargets)
    }
    memberScreen<ChallengeHistoryRoute> { entry ->
        val actor = (LocalSession.current as? SessionState.Authenticated)?.profile?.id ?: return@memberScreen
        val model: ChallengesViewModel = hiltViewModel(entry)
        val state by model.ui.collectAsStateWithLifecycle()
        LifecycleResumeEffect(actor) {
            model.enter(actor, history = true)
            onPauseOrDispose { model.hide() }
        }
        ChallengeHistoryScreen(state.resolvedAttempts, state.people, appeal, back, loading = state.loading,
            error = state.error, refresh = model::refreshChallenges)
    }
    memberScreen<DisputeRoute> { entry ->
        val route = entry.toRoute<DisputeRoute>()
        val model: DisputesViewModel = hiltViewModel(entry)
        val state by model.ui.collectAsStateWithLifecycle()
        LifecycleResumeEffect(route) {
            model.enter(route.caseId)
            onPauseOrDispose { model.hide() }
        }
        DisputesScreen(state, route.attemptId, route.caseId, model::updateStatement, model::openAppeal,
            model::submitStatement, back, lookup = model::loadDispute, retry = { model.enter(route.caseId) })
    }
    memberScreen<ProofRoute> { entry ->
        val route = entry.toRoute<ProofRoute>()
        val model: ProofViewModel = hiltViewModel(entry)
        val state by model.ui.collectAsStateWithLifecycle()
        ProofScreen(state, route.attemptId, route.isReviewer, model::selectCaptureKind, model::onPickerCancelled,
            { mime, bytes -> model.uploadSyntheticOrPicked(route.attemptId, mime, bytes) },
            model::openOneTimeProof, model::acknowledgeFirstFrameRendered, model::disposeTransientViewer,
            back, io = model.threads.io, invalid = model::invalidMedia, refresh = { model.checkUpload(route.attemptId) },
            submit = { asset -> model.submitReadyAsset(route.attemptId, asset) },
            vote = { model.vote(route.attemptId, route.version, it) })
    }
    memberScreen<RankingsRoute> { entry ->
        val circle = entry.toRoute<RankingsRoute>().circleId
        WithRoster(entry, circle, back) { roster, actor ->
            val model: RankingsViewModel = hiltViewModel(entry)
            val state by model.ui.collectAsStateWithLifecycle()
            LifecycleResumeEffect(circle) {
                model.loadBoard(circle)
                onPauseOrDispose { model.hide() }
            }
            RankingsScreen(state, model::selectFormat, model::selectWeek, model::decideInvite,
                { model.loadBoard(circle) }, back, roster.members.associate { it.principalId to it.displayName },
                actor, model::propose)
        }
    }
    memberScreen<RitualsRoute> { entry ->
        val actor = (LocalSession.current as? SessionState.Authenticated)?.profile?.id ?: return@memberScreen
        val model: RitualsViewModel = hiltViewModel(entry)
        val state by model.ui.collectAsStateWithLifecycle()
        LifecycleResumeEffect(actor) {
            model.refresh()
            onPauseOrDispose { model.hide() }
        }
        var now by remember { mutableStateOf(clock.now()) }
        val lifecycle = LocalLifecycleOwner.current.lifecycle
        LaunchedEffect(lifecycle, clock) {
            lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                while (true) { now = clock.now(); delay(1000) }
            }
        }
        RitualsScreen(state, model::refresh, model::decide, model::cancel, model::checkIn, back, actor, now)
    }
    memberScreen<RitualPlanRoute> { entry ->
        val circle = entry.toRoute<RitualPlanRoute>().circleId
        val session = LocalSession.current as? SessionState.Authenticated ?: return@memberScreen
        WithRoster(entry, circle, back) { roster, actor ->
            val model: RitualsViewModel = hiltViewModel(entry)
            val state by model.ui.collectAsStateWithLifecycle()
            PlanRitual(roster.activeCircle!!.name, roster.members.filter { it.principalId != actor }
                .associate { it.principalId to it.displayName }, session.profile.zone, clock.now(), state,
                { model.create(circle, it) }, back) {
                nav.navigate(RitualsRoute) { popUpTo<RitualPlanRoute> { inclusive = true } }
            }
        }
    }
}
