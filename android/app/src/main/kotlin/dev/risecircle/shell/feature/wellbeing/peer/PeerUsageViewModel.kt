package dev.risecircle.shell.feature.wellbeing.peer

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Isolated S36 ViewModel for rendering clearly labeled synthetic peer usage states.
 * Never reads `core.usage` private device reducer.
 */
class PeerUsageViewModel {
    private val _summary = MutableStateFlow<PeerUsageSummaryDto?>(null)
    val summary: StateFlow<PeerUsageSummaryDto?> = _summary.asStateFlow()

    fun loadSyntheticFixture(dto: PeerUsageSummaryDto) {
        _summary.value = dto.copy(syntheticBanner = "SYNTHETIC TEST DATA ONLY")
    }

    fun statusDescription(dto: PeerUsageSummaryDto): String = when (dto.state) {
        PeerUsageState.AVAILABLE -> "Available (${dto.totalObservedSeconds ?: 0}s)"
        PeerUsageState.UNAVAILABLE -> "Unavailable (no measurement or coverage unknown)"
        PeerUsageState.HIDDEN -> "Hidden by doer consent or policy"
        PeerUsageState.STALE -> "Stale (last updated >30m ago)"
    }
}
