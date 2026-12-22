package dev.risecircle.shell.feature.wellbeing

import android.content.Context
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.concurrency.Clock
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.usage.UsageAccessChecker
import dev.risecircle.shell.core.usage.UsageCoverage
import dev.risecircle.shell.core.usage.UsageReader
import dev.risecircle.shell.core.usage.UsageRefreshWorker
import dev.risecircle.shell.core.usage.UsageSnapshot
import dev.risecircle.shell.feature.recovery.RecoveryStore
import java.time.ZoneId
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

data class WellbeingUiState(
    val hasUsageAccess: Boolean = false,
    val loading: Boolean = false,
    val snapshot: UsageSnapshot? = null,
    val disclosureAccepted: Boolean = false,
    val threshold: Int = 60,
    val offer: Boolean = false,
    val issue: String? = null
)

@HiltViewModel
class WellbeingViewModel @Inject constructor(
    @ApplicationContext private val context: Context,
    private val accessChecker: UsageAccessChecker,
    private val usageReader: UsageReader,
    private val sessionManager: SessionManager
) : ViewModel() {

    private val _uiState = MutableStateFlow(WellbeingUiState())
    val uiState: StateFlow<WellbeingUiState> = _uiState.asStateFlow()

    @Inject lateinit var recovery: RecoveryStore
    @Inject lateinit var threads: AppDispatchers
    @Inject lateinit var clock: Clock
    private var readJob: Job? = null

    fun onResumeCheck() = refreshNow()

    internal fun hide() {
        readJob?.cancel()
        _uiState.value = WellbeingUiState()
    }

    fun acceptDisclosureAndOpenSettings() {
        _uiState.value = _uiState.value.copy(disclosureAccepted = true)
        try {
            context.startActivity(accessChecker.usageAccessSettingsIntent())
        } catch (_: RuntimeException) {
            _uiState.value = _uiState.value.copy(issue = "Open Usage Access in Android settings.")
        }
    }

    internal fun dismissOffer() { _uiState.value = _uiState.value.copy(offer = false) }

    internal fun saveThreshold(minutes: Int) {
        val owner = (sessionManager.state.value as? SessionState.Authenticated)?.sessionId ?: return
        if (minutes !in 15..720) return
        viewModelScope.launch {
            try {
                recovery.threshold(owner, minutes)
                _uiState.value = _uiState.value.copy(threshold = minutes, issue = null)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                _uiState.value = _uiState.value.copy(issue = "Couldn’t save your threshold.")
            }
        }
    }

    fun refreshNow() {
        val active = sessionManager.state.value as? SessionState.Authenticated ?: return
        val owner = active.sessionId
        readJob?.cancel()
        _uiState.value = _uiState.value.copy(loading = true, snapshot = null, issue = null, offer = false)
        readJob = viewModelScope.launch {
            try {
                val result = withContext(threads.io) {
                    val zone = ZoneId.of(active.profile.zone)
                    val sample = usageReader.refreshToday(owner, zone, clock.now().toEpochMilli())
                    if (!accessChecker.hasUsageAccess() || sample.coverage == UsageCoverage.DENIED) {
                        UsageRefreshWorker.cancel(context)
                        usageReader.purgeOnRevocation(owner)
                        UsageSnapshot.denied(sample.date, sample.asOfMs, owner)
                    } else {
                        UsageRefreshWorker.schedule(context)
                        sample
                    }
                }
                val marker = recovery.forSession(owner)
                val minutes = result.observedSeconds?.div(60L)?.toInt()
                val offer = minutes != null && result.coverage == UsageCoverage.COMPLETE && !result.isStale &&
                    minutes >= marker.excessiveUsageThresholdMinutes && recovery.claimPrompt(owner, result.date, minutes)
                if (sessionManager.state.value == active) _uiState.value = _uiState.value.copy(
                    hasUsageAccess = result.coverage != UsageCoverage.DENIED, snapshot = result,
                    threshold = marker.excessiveUsageThresholdMinutes, loading = false, offer = offer
                )
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                _uiState.value = WellbeingUiState(issue = "Screen time is unavailable. Check access or try again.")
            }
        }
    }
}

internal fun UsageSnapshot?.summary(): String {
    val sample = this ?: return "Unknown"
    val seconds = sample.observedSeconds ?: return "Unknown"
    if (sample.coverage == UsageCoverage.UNKNOWN || sample.coverage == UsageCoverage.DENIED) return "Unknown"
    return if (seconds in 1L..59L) "$seconds seconds" else (seconds / 60).toString() + " min"
}
