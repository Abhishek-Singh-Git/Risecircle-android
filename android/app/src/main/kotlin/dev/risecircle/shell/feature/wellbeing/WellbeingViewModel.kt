package dev.risecircle.shell.feature.wellbeing

import android.content.Context
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.usage.UsageAccessChecker
import dev.risecircle.shell.core.usage.UsageCoverage
import dev.risecircle.shell.core.usage.UsageReader
import dev.risecircle.shell.core.usage.UsageRefreshWorker
import dev.risecircle.shell.core.usage.UsageSnapshot
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class WellbeingUiState(
    val hasUsageAccess: Boolean = false,
    val loading: Boolean = false,
    val snapshot: UsageSnapshot? = null,
    val disclosureAccepted: Boolean = false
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

    private fun currentGeneration(): String =
        (sessionManager.state.value as? SessionState.Authenticated)?.sessionId ?: "device-local"

    fun onResumeCheck() {
        val granted = accessChecker.hasUsageAccess()
        _uiState.value = _uiState.value.copy(hasUsageAccess = granted)
        if (!granted) {
            UsageRefreshWorker.cancel(context)
            viewModelScope.launch {
                usageReader.purgeOnRevocation(currentGeneration())
                _uiState.value = _uiState.value.copy(
                    hasUsageAccess = false,
                    snapshot = UsageSnapshot(
                        date = "",
                        observedSeconds = null,
                        coverage = UsageCoverage.DENIED,
                        asOfMs = System.currentTimeMillis(),
                        sourceGeneration = currentGeneration()
                    )
                )
            }
        } else {
            UsageRefreshWorker.schedule(context)
            refreshNow()
        }
    }

    fun acceptDisclosureAndOpenSettings() {
        _uiState.value = _uiState.value.copy(disclosureAccepted = true)
        context.startActivity(accessChecker.usageAccessSettingsIntent())
    }

    fun refreshNow() {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(loading = true)
            val snap = usageReader.refreshToday(sourceGeneration = currentGeneration())
            _uiState.value = _uiState.value.copy(
                hasUsageAccess = snap.coverage != UsageCoverage.DENIED,
                loading = false,
                snapshot = snap
            )
        }
    }
}
