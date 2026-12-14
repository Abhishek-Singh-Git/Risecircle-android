package dev.risecircle.shell.feature.wellbeing.peer

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * Isolated S36 peer usage projection DTOs.
 * Disconnected from `core.usage` private local reducer until P1.
 */
@Serializable
enum class PeerUsageState {
    @SerialName("available")
    AVAILABLE,

    @SerialName("unavailable")
    UNAVAILABLE,

    @SerialName("hidden")
    HIDDEN,

    @SerialName("stale")
    STALE
}

@Serializable
data class PeerAppUsageDto(
    @SerialName("app_package") val appPackage: String,
    @SerialName("observed_seconds") val observedSeconds: Int? = null,
    @SerialName("last_used_at") val lastUsedAt: String? = null
)

@Serializable
data class PeerUsageSummaryDto(
    @SerialName("contract_id") val contractId: String,
    @SerialName("local_date") val localDate: String,
    val state: PeerUsageState,
    @SerialName("total_observed_seconds") val totalObservedSeconds: Int? = null,
    @SerialName("totals_include_hidden_disclosure") val totalsIncludeHiddenDisclosure: Boolean = false,
    val coverage: String? = null,
    @SerialName("as_of") val asOf: String? = null,
    @SerialName("last_used_at") val lastUsedAt: String? = null,
    @SerialName("last_keyguard_hidden_at") val lastKeyguardHiddenAt: String? = null,
    @SerialName("last_screen_interactive_at") val lastScreenInteractiveAt: String? = null,
    val apps: List<PeerAppUsageDto> = emptyList(),
    val syntheticBanner: String = "SYNTHETIC TEST DATA ONLY"
)
