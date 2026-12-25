package dev.risecircle.shell.core.usage

import kotlinx.serialization.Serializable

/** Coverage status of a locally reduced daily usage snapshot. */
enum class UsageCoverage {
    COMPLETE,
    PARTIAL,
    UNKNOWN,
    DENIED
}

enum class UsageEventType {
    ACTIVITY_RESUMED,
    ACTIVITY_PAUSED,
    ACTIVITY_STOPPED,
    KEYGUARD_HIDDEN,
    KEYGUARD_SHOWN,
    SCREEN_INTERACTIVE,
    SCREEN_NON_INTERACTIVE,
    DEVICE_SHUTDOWN,
    DEVICE_STARTUP
}

data class RawUsageEvent(
    val packageName: String,
    val eventType: UsageEventType,
    val timestampMs: Long
)

@Serializable
data class UsageInterval(
    val packageName: String,
    val startMs: Long,
    val endMs: Long
)

/**
 * Device-private usage snapshot per D10.
 * Distinguishes measured zero (`observedSeconds == 0L`) from unknown/denied (`observedSeconds == null`).
 */
@Serializable
data class UsageSnapshot(
    val date: String,
    val observedSeconds: Long?,
    val coverage: UsageCoverage,
    val asOfMs: Long,
    val sourceGeneration: String,
    val lastForegroundMs: Long? = null,
    val lastForegroundPackage: String? = null,
    val lastForegroundAppLabel: String? = null,
    val lastKeyguardHiddenMs: Long? = null,
    val lastScreenInteractiveMs: Long? = null,
    val isStale: Boolean = false
) {
    companion object {
        const val STALE_THRESHOLD_MS: Long = 30L * 60L * 1000L

        fun denied(date: String, asOfMs: Long, sourceGeneration: String): UsageSnapshot =
            UsageSnapshot(
                date = date,
                observedSeconds = null,
                coverage = UsageCoverage.DENIED,
                asOfMs = asOfMs,
                sourceGeneration = sourceGeneration,
                isStale = false
            )

        fun unknown(date: String, asOfMs: Long, sourceGeneration: String): UsageSnapshot =
            UsageSnapshot(
                date = date,
                observedSeconds = null,
                coverage = UsageCoverage.UNKNOWN,
                asOfMs = asOfMs,
                sourceGeneration = sourceGeneration,
                isStale = false
            )
    }
}
