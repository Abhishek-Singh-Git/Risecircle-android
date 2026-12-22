package dev.risecircle.shell.core.navigation

import android.content.pm.ApplicationInfo
import androidx.compose.animation.AnimatedVisibilityScope
import androidx.compose.animation.SharedTransitionLayout
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.State
import androidx.compose.runtime.key
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.compose.currentBackStackEntryAsState
import dev.risecircle.shell.core.ui.FloatingPillNav
import dev.risecircle.shell.core.ui.LocalReduceMotion
import dev.risecircle.shell.core.ui.RiseMotion
import dev.risecircle.shell.core.ui.ShellTab
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import dagger.Binds
import dagger.Module
import dagger.hilt.InstallIn
import dagger.hilt.android.components.ActivityComponent
import dev.risecircle.shell.core.push.DeviceNotificationControls
import dev.risecircle.shell.core.push.InboxActions
import dev.risecircle.shell.core.push.InboxScreen
import dev.risecircle.shell.core.push.InboxViewModel
import dev.risecircle.shell.core.push.PreferencesScreen
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.feature.chat.ChatPage
import dev.risecircle.shell.feature.chat.ChatViewModel
import dev.risecircle.shell.core.ui.DeviceDetails
import dev.risecircle.shell.core.ui.LabRoute
import dev.risecircle.shell.core.ui.LabViewModel
import dev.risecircle.shell.feature.auth.AuthNavEvent
import dev.risecircle.shell.feature.auth.AuthViewModel
import dev.risecircle.shell.feature.auth.ProfileScreen
import dev.risecircle.shell.feature.auth.RecoverConfirmScreen
import dev.risecircle.shell.feature.auth.RecoverRequestScreen
import dev.risecircle.shell.feature.auth.RecoverVerifyScreen
import dev.risecircle.shell.feature.auth.SignInScreen
import dev.risecircle.shell.feature.auth.SignUpScreen
import dev.risecircle.shell.feature.auth.VerifyOtpScreen
import androidx.navigation.toRoute
import dev.risecircle.shell.feature.challenges.ChallengesScreen
import dev.risecircle.shell.feature.challenges.ChallengesViewModel
import dev.risecircle.shell.feature.challenges.history.ChallengeHistoryScreen
import dev.risecircle.shell.feature.circles.CircleDetailScreen
import dev.risecircle.shell.feature.circles.CirclesHubScreen
import dev.risecircle.shell.feature.circles.CirclesViewModel
import dev.risecircle.shell.feature.disputes.DisputesScreen
import dev.risecircle.shell.feature.disputes.DisputesViewModel
import dev.risecircle.shell.feature.profile.deletion.DeletionScreen
import dev.risecircle.shell.feature.profile.deletion.DeletionViewModel
import dev.risecircle.shell.feature.proof.ProofScreen
import dev.risecircle.shell.feature.proof.ProofViewModel
import dev.risecircle.shell.feature.rankings.RankingsScreen
import dev.risecircle.shell.feature.rankings.RankingsViewModel
import dev.risecircle.shell.feature.rituals.RitualsScreen
import dev.risecircle.shell.feature.rituals.RitualsViewModel
import dev.risecircle.shell.feature.recovery.RecoveryController
import dev.risecircle.shell.feature.recovery.RecoveryScreen
import dev.risecircle.shell.feature.safety.BlockedListScreen
import dev.risecircle.shell.feature.safety.SafetyViewModel
import dev.risecircle.shell.feature.support.SupportJourneyScreen
import dev.risecircle.shell.feature.support.SupportJourneyViewModel
import javax.inject.Inject
import kotlinx.serialization.Serializable

interface AppGraph {
    @Composable fun Root()
}

@Serializable internal data object Lab
@Serializable internal data object Details
@Serializable internal data object AuthSignIn
@Serializable internal data object AuthSignUp
@Serializable internal data object AuthVerifyOtp
@Serializable internal data object AuthRecoverRequest
@Serializable internal data object AuthRecoverVerify
@Serializable internal data object AuthRecoverConfirm
@Serializable internal data object AuthProfile
@Serializable internal data object CirclesHub
@Serializable internal data class CircleDetail(val circleId: String)
@Serializable internal data class ChatRoute(val circleId: String)
@Serializable internal data class InboxRoute(val itemId: String? = null)
@Serializable internal data object NotificationPreferences
@Serializable internal data object SafetyBlocks
@Serializable internal data object SupportJourney
@Serializable internal data object RecoveryRoute
@Serializable internal data class ChallengesRoute(val circleId: String = "")
@Serializable internal data class ProofRoute(val attemptId: String, val isReviewer: Boolean = false)
@Serializable internal data object ChallengeHistoryRoute
@Serializable internal data class DisputeRoute(val attemptId: String, val caseId: String? = null)
@Serializable internal data class RankingsRoute(val circleId: String)
@Serializable internal data object RitualsRoute
@Serializable internal data object AccountDeletionRoute

class DiagnosticGraph @Inject constructor() : AppGraph {
    @Inject internal lateinit var inbox: InboxActions

    @Composable
    override fun Root() {
        val authModel: AuthViewModel = hiltViewModel()
        val ui = authModel.ui.collectAsStateWithLifecycle()
        val session by authModel.sessionState.collectAsStateWithLifecycle()
        val navEvent by authModel.nav.collectAsStateWithLifecycle()
        val debug = LocalContext.current.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
        val controller = rememberNavController()
        val entry by controller.currentBackStackEntryAsState()
        val destination = entry?.destination
        val currentTab = destination?.section()
        val reduced = LocalReduceMotion.current
        val start: Any = remember { if (session is SessionState.Authenticated) Today else AuthSignIn }

        // SessionState is the only source of authority, including after process recreation.
        LaunchedEffect(session, destination) {
            val screen = destination ?: return@LaunchedEffect
            if (debug && (screen.hasRoute<Lab>() || screen.hasRoute<Details>())) return@LaunchedEffect
            when (session) {
                is SessionState.Authenticated -> if (screen.isPublicEntry()) controller.replaceStack(Today)
                is SessionState.SignedOut -> if (!screen.isPublicEntry() && !screen.hasRoute<AccountDeletionRoute>()) {
                    controller.replaceStack(AuthSignIn)
                }
                SessionState.Restoring -> Unit
            }
        }
        val pending by inbox.pendingTarget.collectAsStateWithLifecycle()
        LaunchedEffect(pending, session, destination) {
            val target = pending ?: return@LaunchedEffect
            val active = session as? SessionState.Authenticated ?: return@LaunchedEffect
            if (destination == null || destination.isPublicEntry()) return@LaunchedEffect
            if (active.sessionId == target.sessionId) {
                controller.navigate(InboxRoute(target.itemId)) { launchSingleTop = true }
            }
            inbox.clearTarget()
        }
        LaunchedEffect(navEvent, session) {
            if (session is SessionState.Restoring) return@LaunchedEffect
            if (session is SessionState.SignedOut) {
                when (navEvent) {
                    AuthNavEvent.ToVerifyEmail -> controller.navigate(AuthVerifyOtp) { launchSingleTop = true }
                    AuthNavEvent.ToSignIn -> if (controller.currentDestination?.hasRoute<AuthSignIn>() != true) {
                        controller.replaceStack(AuthSignIn)
                    }
                    AuthNavEvent.ToRecoverVerify -> controller.navigate(AuthRecoverVerify) { launchSingleTop = true }
                    AuthNavEvent.ToRecoverConfirm -> controller.navigate(AuthRecoverConfirm) { launchSingleTop = true }
                    AuthNavEvent.ToProfile, null -> Unit
                }
            }
            if (navEvent != null) authModel.consumeNav()
        }

        CompositionLocalProvider(LocalSession provides session) {
            if (session is SessionState.Restoring) {
                SessionPlaceholder()
                return@CompositionLocalProvider
            }
            Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                SharedTransitionLayout(Modifier.weight(1f).fillMaxWidth()) {
                    // Only the non-sensitive diagnostic title is shared across destinations.
                    val detailBounds: @Composable (AnimatedVisibilityScope) -> Modifier = { scope ->
                        if (LocalReduceMotion.current) Modifier else Modifier.sharedBounds(
                            rememberSharedContentState("device-diagnostics"), scope
                        )
                    }
                    NavHost(
                        navController = controller,
                        startDestination = start,
                        modifier = if (currentTab == null) Modifier.fillMaxSize() else Modifier.fillMaxSize()
                            .consumeWindowInsets(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom)),
                        enterTransition = {
                            if (reduced) EnterTransition.None else fadeIn(RiseMotion.response(false)) +
                                slideInHorizontally(RiseMotion.settle(false)) { it / 14 }
                        },
                        exitTransition = { if (reduced) ExitTransition.None else fadeOut(RiseMotion.response(false)) },
                        popEnterTransition = { if (reduced) EnterTransition.None else fadeIn(RiseMotion.response(false)) },
                        popExitTransition = {
                            if (reduced) ExitTransition.None else fadeOut(RiseMotion.response(false)) +
                                slideOutHorizontally(RiseMotion.settle(false)) { it / 14 }
                        }
                    ) {
                        if (debug) {
                            composable<Lab> { lab ->
                                LabRoute(
                                    model = hiltViewModel<LabViewModel>(lab),
                                    openDetails = { controller.navigate(Details) { launchSingleTop = true } },
                                    openAuth = { controller.popBackStack() },
                                    detailsModifier = detailBounds(this)
                                )
                            }
                            composable<Details> {
                                DeviceDetails(detailBounds(this)) { controller.popBackStack() }
                            }
                        }
                        authRoutes(controller, authModel, ui, if (debug) {
                            { controller.navigate(Lab) { launchSingleTop = true } }
                        } else null)
                    }
                }
                if (session is SessionState.Authenticated && currentTab != null) {
                    FloatingPillNav(currentTab, controller::selectSection)
                }
            }
        }
    }
}

private fun androidx.navigation.NavGraphBuilder.authRoutes(
    controller: NavHostController,
    model: AuthViewModel,
    ui: State<dev.risecircle.shell.feature.auth.AuthUiState>,
    openLab: (() -> Unit)?
) {
    publicScreen<AuthSignIn> {
        SignInScreen(
            ui = ui.value,
            sessionState = LocalSession.current,
            openLab = openLab?.let { open -> { model.clearSecretsOnLeave(); open() } },
            onEmail = model::updateEmail,
            onPassword = model::updatePassword,
            onSignIn = model::signIn,
            onGoSignUp = {
                model.clearSecretsOnLeave()
                controller.navigate(AuthSignUp) { launchSingleTop = true }
            },
            onGoRecover = {
                model.clearSecretsOnLeave()
                controller.navigate(AuthRecoverRequest) { launchSingleTop = true }
            }
        )
    }
    publicScreen<AuthSignUp> {
        SignUpScreen(
            ui = ui.value,
            onDisplayName = model::updateDisplayName,
            onEmail = model::updateEmail,
            onPassword = model::updatePassword,
            onZone = model::updateZone,
            onAdult = model::updateAdultConfirmed,
            onTerms = model::updateTermsAccepted,
            onSubmit = model::register,
            onBack = {
                model.clearSecretsOnLeave()
                controller.popBackStack()
            }
        )
    }
    publicScreen<AuthVerifyOtp> {
        if (ui.value.email.isBlank()) {
            LaunchedEffect(Unit) { controller.replaceStack(AuthSignIn) }
            return@publicScreen
        }
        VerifyOtpScreen(
            ui = ui.value,
            onCode = model::updateOtpCode,
            onVerify = model::verifyEmail,
            onResend = model::resendVerificationOtp,
            onBack = {
                model.clearSecretsOnLeave()
                controller.popBackStack()
            }
        )
    }
    publicScreen<AuthRecoverRequest> {
        RecoverRequestScreen(
            ui = ui.value,
            onEmail = model::updateEmail,
            onSend = model::requestPasswordReset,
            onBack = {
                model.clearSecretsOnLeave()
                controller.popBackStack()
            }
        )
    }
    publicScreen<AuthRecoverVerify> {
        if (ui.value.email.isBlank()) {
            LaunchedEffect(Unit) { controller.popBackStack(AuthRecoverRequest, inclusive = false) }
            return@publicScreen
        }
        RecoverVerifyScreen(
            ui = ui.value,
            onCode = model::updateOtpCode,
            onVerify = model::verifyPasswordReset,
            onBack = {
                model.clearSecretsOnLeave()
                controller.popBackStack()
            }
        )
    }
    publicScreen<AuthRecoverConfirm> {
        if (!model.hasResetGrant && !ui.value.busy && model.nav.value == null) {
            LaunchedEffect(Unit) {
                if (controller.currentDestination?.hasRoute<AuthRecoverConfirm>() == true) {
                    controller.popBackStack(AuthRecoverRequest, inclusive = false)
                }
            }
            return@publicScreen
        }
        RecoverConfirmScreen(
            ui = ui.value,
            onNewPassword = model::updateNewPassword,
            onConfirm = model::confirmPasswordReset,
            onCancel = {
                model.clearSecretsOnLeave()
                controller.popBackStack(AuthSignIn, inclusive = false)
            }
        )
    }
    memberScreen<Today> {
        TodayLanding(
            openCircles = { controller.selectSection(ShellTab.Circles) },
            openInbox = { controller.navigate(InboxRoute()) { launchSingleTop = true } }
        )
    }
    memberScreen<ChooseChallengeCircle> {
        CircleChooser(
            tab = ShellTab.Challenges,
            choose = { id -> controller.navigate(ChallengesRoute(id)) { launchSingleTop = true } },
            openCircles = { controller.selectSection(ShellTab.Circles) },
            history = { controller.navigate(ChallengeHistoryRoute) { launchSingleTop = true } }
        )
    }
    memberScreen<ChooseRankingsCircle> {
        CircleChooser(
            tab = ShellTab.Rankings,
            choose = { id -> controller.navigate(RankingsRoute(id)) { launchSingleTop = true } },
            openCircles = { controller.selectSection(ShellTab.Circles) }
        )
    }
    composable<AuthProfile> {
        SessionGate { active ->
            ProfileScreen(
                profile = active.profile,
                busy = ui.value.busy,
                onLogout = { model.logout(allDevices = false) },
                onLogoutAll = { model.logout(allDevices = true) },
                onOpenCircles = { controller.selectSection(ShellTab.Circles) },
                onOpenBlocked = { controller.navigate(SafetyBlocks) { launchSingleTop = true } },
                onOpenDeleteAccount = { controller.navigate(AccountDeletionRoute) { launchSingleTop = true } },
                openLab = openLab,
                openInbox = { controller.navigate(InboxRoute()) { launchSingleTop = true } },
                openPreferences = { controller.navigate(NotificationPreferences) { launchSingleTop = true } }
            )
        }
    }
    memberScreen<CirclesHub> { entry ->
        val circlesModel: CirclesViewModel = hiltViewModel(entry)
        val cUi by circlesModel.ui.collectAsStateWithLifecycle()
        CirclesHubScreen(
            state = cUi,
            onRefresh = circlesModel::refreshHub,
            onCreateName = circlesModel::updateCreateName,
            onCreateCapacity = circlesModel::updateCreateCapacity,
            onCreateSecret = circlesModel::updateCreateSecret,
            onCreateSubmit = circlesModel::createCircle,
            onJoinName = circlesModel::updateJoinName,
            onJoinSecret = circlesModel::updateJoinSecret,
            onJoinSubmit = circlesModel::requestJoin,
            onWithdrawRequest = circlesModel::withdrawJoinRequest,
            onAcceptTransfer = circlesModel::acceptTransfer,
            onOpenCircle = { cid -> controller.navigate(CircleDetail(cid)) { launchSingleTop = true } },
            onOpenRituals = { controller.navigate(RitualsRoute) { launchSingleTop = true } },
            onInbox = { controller.navigate(InboxRoute()) { launchSingleTop = true } },
            onOpenBlocked = { controller.navigate(SafetyBlocks) { launchSingleTop = true } },
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<CircleDetail> { entry ->
        val route = entry.toRoute<CircleDetail>()
        val circlesModel: CirclesViewModel = hiltViewModel(entry)
        val safetyModel: SafetyViewModel = hiltViewModel(entry)
        val cUi by circlesModel.ui.collectAsStateWithLifecycle()
        val sUi by safetyModel.ui.collectAsStateWithLifecycle()
        CircleDetailScreen(
            circleId = route.circleId,
            state = cUi,
            safetyState = sUi,
            onLoad = circlesModel::openCircle,
            onPauseDetail = circlesModel::pauseDetail,
            onDecideRequest = circlesModel::decideRequest,
            onRotateInput = circlesModel::updateRotateSecret,
            onRotateSubmit = circlesModel::rotateSecret,
            onRemoveMember = circlesModel::removeMember,
            onOfferTransfer = circlesModel::offerTransfer,
            onLeave = circlesModel::leaveCircle,
            onDisband = circlesModel::disbandCircle,
            onReport = safetyModel::report,
            onBlock = safetyModel::block,
            currentUserId = (LocalSession.current as? SessionState.Authenticated)?.profile?.id,
            onOpenChat = { controller.navigate(ChatRoute(route.circleId)) { launchSingleTop = true } },
            onOpenRankings = {
                controller.navigate(RankingsRoute(circleId = route.circleId)) {
                    launchSingleTop = true
                }
            },
            onBack = {
                circlesModel.consumeMembershipLost()
                controller.popBackStack()
            }
        )
    }
    memberScreen<InboxRoute> { entry ->
        val target = entry.toRoute<InboxRoute>().itemId
        val inboxModel: InboxViewModel = hiltViewModel(entry)
        val state by inboxModel.ui.collectAsStateWithLifecycle()
        key(target) {
            LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { inboxModel.refresh() }
            InboxScreen(
                state, target, inboxModel::refresh, inboxModel::markRead,
                onPreferences = { controller.navigate(NotificationPreferences) { launchSingleTop = true } },
                onChat = { controller.navigate(ChatRoute(it)) { launchSingleTop = true } },
                onBack = { controller.popBackStack() }
            )
        }
    }
    memberScreen<NotificationPreferences> { entry ->
        val inboxModel: InboxViewModel = hiltViewModel(entry)
        val state by inboxModel.prefs.collectAsStateWithLifecycle()
        LaunchedEffect(inboxModel) { if (state.result == null) inboxModel.loadPreferences() }
        PreferencesScreen(state, inboxModel::loadPreferences, inboxModel::change, inboxModel::save,
            onBack = { controller.popBackStack() }, deviceControls = { DeviceNotificationControls() })
    }
    memberScreen<ChatRoute> { entry ->
        val active = LocalSession.current as? SessionState.Authenticated ?: return@memberScreen
        ChatPage(
            id = entry.toRoute<ChatRoute>().circleId, session = active,
            circles = hiltViewModel<CirclesViewModel>(entry), safety = hiltViewModel<SafetyViewModel>(entry),
            chat = hiltViewModel<ChatViewModel>(entry), back = { controller.popBackStack() }
        )
    }
    memberScreen<SafetyBlocks> { entry ->
        val safetyModel: SafetyViewModel = hiltViewModel(entry)
        val sUi by safetyModel.ui.collectAsStateWithLifecycle()
        BlockedListScreen(
            state = sUi,
            onRefresh = safetyModel::refreshBlocks,
            onUnblock = safetyModel::unblock,
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<SupportJourney> {
        val supportJourney = androidx.compose.runtime.remember { SupportJourneyViewModel() }
        val jUi by supportJourney.uiState.collectAsStateWithLifecycle()
        SupportJourneyScreen(
            state = jUi,
            onDismissToday = supportJourney::dismissForToday,
            onOverrideNow = supportJourney::overrideOfflineImmediately,
            onRevokeGrant = supportJourney::onGrantRevoked,
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<RecoveryRoute> {
        val recovery = androidx.compose.runtime.remember {
            RecoveryController(monotonicClockMs = android.os.SystemClock::elapsedRealtime)
        }
        val rState by recovery.state.collectAsStateWithLifecycle()
        val rOffer by recovery.offer.collectAsStateWithLifecycle()
        RecoveryScreen(
            state = rState,
            offer = rOffer,
            onStartBreathing = { recovery.startBreathing() },
            onStartFocus = { recovery.startFocus() },
            onPause = recovery::pause,
            onCancel = recovery::cancel,
            onDismissOffer = recovery::dismissOffer,
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<ChallengesRoute> { entry ->
        val route = entry.toRoute<ChallengesRoute>()
        val challengesModel: ChallengesViewModel = hiltViewModel(entry)
        val safetyModel: SafetyViewModel = hiltViewModel(entry)
        val cUi by challengesModel.ui.collectAsStateWithLifecycle()
        LaunchedEffect(route.circleId) {
            challengesModel.refreshChallenges()
        }
        ChallengesScreen(
            state = cUi,
            circleId = route.circleId,
            availableMembers = emptyList(),
            availableGoals = emptyList(),
            remainingSecondsProvider = challengesModel::remainingSeconds,
            onUpdateDraft = { cond, stakes, hours, mode ->
                challengesModel.updateDraft(conditions = cond, stakes = stakes, hoursAhead = hours, mode = mode)
            },
            onToggleParticipant = challengesModel::toggleParticipant,
            onSelectGoal = challengesModel::selectGoal,
            onCreateChallenge = challengesModel::createChallenge,
            onDecideAttempt = challengesModel::decideAttempt,
            onReportParty = { safetyModel.report("user", it, "challenge_abuse") },
            onBlockParty = safetyModel::block,
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<ProofRoute> { entry ->
        val route = entry.toRoute<ProofRoute>()
        val proofModel: ProofViewModel = hiltViewModel(entry)
        val pUi by proofModel.ui.collectAsStateWithLifecycle()
        ProofScreen(
            state = pUi,
            attemptId = route.attemptId,
            isReviewer = route.isReviewer,
            onSelectKind = proofModel::selectCaptureKind,
            onPickerCancelled = proofModel::onPickerCancelled,
            onUploadSynthetic = { mime, bytes ->
                proofModel.uploadSyntheticOrPicked(route.attemptId, mime, bytes)
            },
            onOpenOneTimeProof = proofModel::openOneTimeProof,
            onFirstFrameRendered = proofModel::acknowledgeFirstFrameRendered,
            onDisposeViewer = proofModel::disposeTransientViewer,
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<ChallengeHistoryRoute> { entry ->
        val challengesModel: ChallengesViewModel = hiltViewModel(entry)
        val cUi by challengesModel.ui.collectAsStateWithLifecycle()
        LaunchedEffect(Unit) { challengesModel.refreshChallenges() }
        ChallengeHistoryScreen(
            items = cUi.resolvedAttempts,
            partyNames = emptyMap(),
            onOpenAppeal = { aid ->
                controller.navigate(DisputeRoute(attemptId = aid)) { launchSingleTop = true }
            },
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<DisputeRoute> { entry ->
        val route = entry.toRoute<DisputeRoute>()
        val disputesModel: DisputesViewModel = hiltViewModel(entry)
        val dUi by disputesModel.ui.collectAsStateWithLifecycle()
        LaunchedEffect(route.caseId) {
            route.caseId?.let { disputesModel.loadDispute(it) }
        }
        DisputesScreen(
            state = dUi,
            attemptId = route.attemptId,
            caseId = route.caseId,
            onUpdateStatement = disputesModel::updateStatement,
            onOpenAppeal = disputesModel::openAppeal,
            onSubmitStatement = disputesModel::submitStatement,
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<RankingsRoute> { entry ->
        val route = entry.toRoute<RankingsRoute>()
        val rankingsModel: RankingsViewModel = hiltViewModel(entry)
        val rUi by rankingsModel.ui.collectAsStateWithLifecycle()
        LaunchedEffect(route.circleId) { rankingsModel.loadBoard(route.circleId) }
        RankingsScreen(
            state = rUi,
            onSelectFormat = rankingsModel::selectFormat,
            onSelectWeek = rankingsModel::selectWeek,
            onDecideInvite = rankingsModel::decideInvite,
            onRefresh = { rankingsModel.loadBoard(route.circleId) },
            onBack = { controller.popBackStack() }
        )
    }
    memberScreen<RitualsRoute> { entry ->
        val ritualsModel: RitualsViewModel = hiltViewModel(entry)
        val rUi by ritualsModel.ui.collectAsStateWithLifecycle()
        LaunchedEffect(Unit) { ritualsModel.refresh() }
        RitualsScreen(
            state = rUi,
            onRefresh = ritualsModel::refresh,
            onDecide = ritualsModel::decide,
            onCancel = ritualsModel::cancel,
            onCheckIn = ritualsModel::checkIn,
            onBack = { controller.popBackStack() }
        )
    }
    composable<AccountDeletionRoute> { entry ->
        val deletionModel: DeletionViewModel = hiltViewModel(entry)
        val dUi by deletionModel.ui.collectAsStateWithLifecycle()
        val currentSession = LocalSession.current
        // A successful deletion clears the session before publishing the one-time receipt.
        // While that result is in flight, neither show the old form nor discard its owner.
        if (currentSession !is SessionState.Authenticated && dUi.receipt == null) {
            SessionPlaceholder()
            LaunchedEffect(dUi.submitting) {
                if (!dUi.submitting && controller.currentBackStackEntry == entry) {
                    controller.replaceStack(AuthSignIn)
                }
            }
        } else {
            LaunchedEffect(currentSession is SessionState.Authenticated) {
                if (currentSession is SessionState.Authenticated && dUi.impact == null && dUi.receipt == null) {
                    deletionModel.loadImpact()
                }
            }
            DisposableEffect(Unit) {
                onDispose { deletionModel.clearSecrets() }
            }
            DeletionScreen(
                state = dUi,
                onRetryImpact = deletionModel::loadImpact,
                onOpenCircle = { cid ->
                    deletionModel.clearSecrets()
                    controller.navigate(CircleDetail(cid)) { launchSingleTop = true }
                },
                onPassword = deletionModel::updatePassword,
                onConfirmToggle = deletionModel::updateConfirmed,
                onSubmitDeletion = deletionModel::submitDeletion,
                onCheckStatus = deletionModel::checkStatus,
                onDoneAfterAccepted = {
                    deletionModel.clearSecrets()
                    controller.replaceStack(AuthSignIn)
                },
                onBack = {
                    deletionModel.clearSecrets()
                    controller.popBackStack()
                }
            )
        }
    }
}

@Module
@InstallIn(ActivityComponent::class)
abstract class NavigationModule {
    @Binds abstract fun graph(implementation: DiagnosticGraph): AppGraph
}
