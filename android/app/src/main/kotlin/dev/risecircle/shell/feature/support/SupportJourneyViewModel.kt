package dev.risecircle.shell.feature.support

import dev.risecircle.shell.core.restrictions.FakeRestrictionAdapter
import dev.risecircle.shell.core.restrictions.RestrictionState
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Explicit presentation states for S41 support & intervention journey.
 * Distinguishes requested, queued, active, unavailable, dismissed, and ended clearly.
 */
enum class SupportStageStatus {
    REQUESTED,
    QUEUED,
    ACTIVE,
    UNAVAILABLE,
    DISMISSED,
    ENDED
}

data class SupportJourneyUiState(
    val helperAvailableToday: Boolean = false,
    val permittedScopes: Set<String> = emptySet(),
    val quietHoursActive: Boolean = false,
    val dailyBudgetMinutes: Int = 30,
    val remainingNudgeReceive: Int = 3,
    val remainingNudgeSend: Int = 5,
    val stageStatus: SupportStageStatus = SupportStageStatus.UNAVAILABLE,
    val stageExplanation: String = "No active intervention.",
    val grantVersion: Int = 1,
    val syntheticRestrictionTestMode: Boolean = false,
    val restrictionState: RestrictionState = RestrictionState.Idle,
    val statusBanner: String? = null
)

/**
 * Connects helper availability, permitted actions, intervention history, budgets,
 * quiet hours, grant withdrawal, and test-only fake restriction presentation.
 * Local override always succeeds without network against [FakeRestrictionAdapter].
 */
class SupportJourneyViewModel(
    private val restrictionAdapter: FakeRestrictionAdapter? = null
) {
    private val _uiState = MutableStateFlow(SupportJourneyUiState())
    val uiState: StateFlow<SupportJourneyUiState> = _uiState.asStateFlow()

    private var sendInFlight = false

    fun applyAuthoritativeSnapshot(
        helperAvailableToday: Boolean,
        permittedScopes: Set<String>,
        quietHoursActive: Boolean,
        dailyBudgetMinutes: Int,
        remainingNudgeReceive: Int,
        remainingNudgeSend: Int,
        stageStatus: SupportStageStatus,
        stageExplanation: String,
        grantVersion: Int
    ) {
        _uiState.value = _uiState.value.copy(
            helperAvailableToday = helperAvailableToday,
            permittedScopes = permittedScopes,
            quietHoursActive = quietHoursActive,
            dailyBudgetMinutes = dailyBudgetMinutes.coerceIn(5, 480),
            remainingNudgeReceive = remainingNudgeReceive,
            remainingNudgeSend = remainingNudgeSend,
            stageStatus = stageStatus,
            stageExplanation = stageExplanation,
            grantVersion = grantVersion
        )
    }

    fun onGrantRevoked() {
        restrictionAdapter?.releaseOnUnknownAuthority()
        _uiState.value = _uiState.value.copy(
            permittedScopes = emptySet(),
            stageStatus = SupportStageStatus.UNAVAILABLE,
            stageExplanation = "Consent grant withdrawn; peer support paused.",
            restrictionState = restrictionAdapter?.status() ?: RestrictionState.Idle,
            statusBanner = "Grant revoked"
        )
    }

    fun dismissForToday() {
        restrictionAdapter?.stop("dismissed_for_today")
        _uiState.value = _uiState.value.copy(
            stageStatus = SupportStageStatus.DISMISSED,
            stageExplanation = "Dismissed for today at your request.",
            restrictionState = restrictionAdapter?.status() ?: RestrictionState.Idle
        )
    }

    fun triggerSyntheticTimeoutPreview(leaseId: String, appPackage: String, serverExpiresMs: Long) {
        val adapter = restrictionAdapter ?: return
        if (!_uiState.value.syntheticRestrictionTestMode) return
        if (adapter.apply(leaseId, appPackage, 300L, serverExpiresMs)) {
            _uiState.value = _uiState.value.copy(
                stageStatus = SupportStageStatus.ACTIVE,
                stageExplanation = "SYNTHETIC TEST RESTRICTION active for $appPackage.",
                restrictionState = adapter.status()
            )
        }
    }

    /** Offline-capable manual override: immediately releases local fake control. */
    fun overrideOfflineImmediately() {
        restrictionAdapter?.stop("manual_override_offline")
        _uiState.value = _uiState.value.copy(
            stageStatus = SupportStageStatus.ENDED,
            stageExplanation = "Ended by manual override (offline-safe).",
            restrictionState = restrictionAdapter?.status() ?: RestrictionState.Released("manual_override_offline"),
            statusBanner = "Override applied immediately"
        )
    }

    /** Guards against duplicate rapid taps on helper nudge send. */
    fun tryStartNudgeSend(expectedGrantVersion: Int): Boolean {
        if (sendInFlight) return false
        if (expectedGrantVersion != _uiState.value.grantVersion) {
            _uiState.value = _uiState.value.copy(statusBanner = "Grant version changed; refresh required.")
            return false
        }
        if ("nudge" !in _uiState.value.permittedScopes) {
            _uiState.value = _uiState.value.copy(statusBanner = "Nudge scope not granted.")
            return false
        }
        sendInFlight = true
        return true
    }

    fun finishNudgeSend() {
        sendInFlight = false
    }

    /** Clears volatile peer data on pause or denial per S41 database/security rule. */
    fun clearVolatilePeerData() {
        _uiState.value = _uiState.value.copy(
            permittedScopes = emptySet(),
            statusBanner = null
        )
    }
}
