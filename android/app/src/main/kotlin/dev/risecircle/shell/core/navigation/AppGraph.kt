package dev.risecircle.shell.core.navigation

import androidx.compose.runtime.Composable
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
import dev.risecircle.shell.core.session.SessionState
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
    @Composable
    override fun Root() {
        val controller = rememberNavController()
        val authModel: AuthViewModel = hiltViewModel()
        val ui by authModel.ui.collectAsStateWithLifecycle()
        val session by authModel.sessionState.collectAsStateWithLifecycle()
        val navEvent by authModel.nav.collectAsStateWithLifecycle()

        LaunchedEffect(navEvent) {
            when (navEvent) {
                AuthNavEvent.ToVerifyEmail -> controller.navigate(AuthVerifyOtp) { launchSingleTop = true }
                AuthNavEvent.ToSignIn -> controller.navigate(AuthSignIn) {
                    popUpTo(Lab) { inclusive = false }
                    launchSingleTop = true
                }
                AuthNavEvent.ToRecoverVerify -> controller.navigate(AuthRecoverVerify) {
                    launchSingleTop = true
                }
                AuthNavEvent.ToRecoverConfirm -> controller.navigate(AuthRecoverConfirm) {
                    launchSingleTop = true
                }
                AuthNavEvent.ToProfile -> controller.navigate(AuthProfile) {
                    popUpTo(AuthSignIn) { inclusive = true }
                    launchSingleTop = true
                }
                null -> Unit
            }
            if (navEvent != null) authModel.consumeNav()
        }

        NavHost(controller, startDestination = Lab) {
            composable<Lab> { entry ->
                LabRoute(
                    model = hiltViewModel<LabViewModel>(entry),
                    openDetails = { controller.navigate(Details) { launchSingleTop = true } },
                    openAuth = {
                        val dest = if (session is SessionState.Authenticated) AuthProfile else AuthSignIn
                        controller.navigate(dest) { launchSingleTop = true }
                    }
                )
            }
            composable<Details> {
                DeviceDetails { controller.popBackStack() }
            }
            authRoutes(controller, authModel, ui, session)
        }
    }
}

private fun androidx.navigation.NavGraphBuilder.authRoutes(
    controller: NavHostController,
    model: AuthViewModel,
    ui: dev.risecircle.shell.feature.auth.AuthUiState,
    session: SessionState
) {
    composable<AuthSignIn> {
        SignInScreen(
            ui = ui,
            sessionState = session,
            onEmail = model::updateEmail,
            onPassword = model::updatePassword,
            onSignIn = model::signIn,
            onGoSignUp = { controller.navigate(AuthSignUp) { launchSingleTop = true } },
            onGoRecover = { controller.navigate(AuthRecoverRequest) { launchSingleTop = true } }
        )
    }
    composable<AuthSignUp> {
        SignUpScreen(
            ui = ui,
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
    composable<AuthVerifyOtp> {
        VerifyOtpScreen(
            ui = ui,
            onCode = model::updateOtpCode,
            onVerify = model::verifyEmail,
            onResend = model::resendVerificationOtp,
            onBack = {
                model.clearSecretsOnLeave()
                controller.popBackStack()
            }
        )
    }
    composable<AuthRecoverRequest> {
        RecoverRequestScreen(
            ui = ui,
            onEmail = model::updateEmail,
            onSend = model::requestPasswordReset,
            onBack = {
                model.clearSecretsOnLeave()
                controller.popBackStack()
            }
        )
    }
    composable<AuthRecoverVerify> {
        RecoverVerifyScreen(
            ui = ui,
            onCode = model::updateOtpCode,
            onVerify = model::verifyPasswordReset,
            onBack = {
                model.clearSecretsOnLeave()
                controller.popBackStack()
            }
        )
    }
    composable<AuthRecoverConfirm> {
        RecoverConfirmScreen(
            ui = ui,
            onNewPassword = model::updateNewPassword,
            onConfirm = model::confirmPasswordReset,
            onCancel = {
                model.clearSecretsOnLeave()
                controller.popBackStack(AuthSignIn, inclusive = false)
            }
        )
    }
    composable<AuthProfile> {
        // Prevent protected deep-link bypass when not authenticated.
        when (val currentSession = session) {
            is SessionState.Authenticated -> ProfileScreen(
                profile = currentSession.profile,
                busy = ui.busy,
                onLogout = { model.logout(allDevices = false) },
                onLogoutAll = { model.logout(allDevices = true) },
                onOpenCircles = { controller.navigate(CirclesHub) { launchSingleTop = true } },
                onOpenBlocked = { controller.navigate(SafetyBlocks) { launchSingleTop = true } },
                onOpenDeleteAccount = { controller.navigate(AccountDeletionRoute) { launchSingleTop = true } }
            )
            else -> SignInScreen(
                ui = ui,
                sessionState = currentSession,
                onEmail = model::updateEmail,
                onPassword = model::updatePassword,
                onSignIn = model::signIn,
                onGoSignUp = { controller.navigate(AuthSignUp) { launchSingleTop = true } },
                onGoRecover = { controller.navigate(AuthRecoverRequest) { launchSingleTop = true } }
            )
        }
    }
    composable<CirclesHub> { entry ->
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
            onOpenBlocked = { controller.navigate(SafetyBlocks) { launchSingleTop = true } },
            onBack = { controller.popBackStack() }
        )
    }
    composable<CircleDetail> { entry ->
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
    composable<SafetyBlocks> { entry ->
        val safetyModel: SafetyViewModel = hiltViewModel(entry)
        val sUi by safetyModel.ui.collectAsStateWithLifecycle()
        BlockedListScreen(
            state = sUi,
            onRefresh = safetyModel::refreshBlocks,
            onUnblock = safetyModel::unblock,
            onBack = { controller.popBackStack() }
        )
    }
    composable<SupportJourney> {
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
    composable<RecoveryRoute> {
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
    composable<ChallengesRoute> { entry ->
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
    composable<ProofRoute> { entry ->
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
    composable<ChallengeHistoryRoute> { entry ->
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
    composable<DisputeRoute> { entry ->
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
    composable<RankingsRoute> { entry ->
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
    composable<RitualsRoute> { entry ->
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
        val currentSession = session
        if (currentSession !is SessionState.Authenticated && dUi.receipt == null) {
            SignInScreen(
                ui = ui,
                sessionState = currentSession,
                onEmail = model::updateEmail,
                onPassword = model::updatePassword,
                onSignIn = model::signIn,
                onGoSignUp = { controller.navigate(AuthSignUp) { launchSingleTop = true } },
                onGoRecover = { controller.navigate(AuthRecoverRequest) { launchSingleTop = true } }
            )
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
                    controller.navigate(AuthSignIn) {
                        popUpTo(Lab) { inclusive = false }
                        launchSingleTop = true
                    }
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
