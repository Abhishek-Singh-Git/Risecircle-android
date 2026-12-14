package dev.risecircle.shell.feature.recovery

import kotlinx.serialization.Serializable

enum class RecoverySource {
    VOLUNTARY,
    DISTRACTION_LAPSE,
    FAILED_GOAL,
    EXCESSIVE_USAGE
}

enum class BreathingPhase {
    INHALE,
    EXHALE,
    COMPLETE
}

@Serializable
data class RecoveryOffer(
    val source: RecoverySource,
    val date: String,
    val promptText: String
)

@Serializable
sealed interface RecoveryState {
    data object Idle : RecoveryState

    data class Breathing(
        val sessionId: String,
        val startedElapsedMs: Long,
        val pausedElapsedMs: Long? = null,
        val cycleIndex: Int, // 1..5
        val phase: BreathingPhase,
        val secondsRemainingInPhase: Int,
        val reducedMotion: Boolean = false
    ) : RecoveryState

    data class FocusTimer(
        val sessionId: String,
        val startedElapsedMs: Long,
        val targetDurationMs: Long = DEFAULT_FOCUS_MS,
        val remainingMs: Long = DEFAULT_FOCUS_MS,
        val paused: Boolean = false,
        val rebootRestartPrompt: Boolean = false
    ) : RecoveryState

    data class Completed(val kind: String) : RecoveryState

    companion object {
        const val BREATHING_CYCLES = 5
        const val INHALE_MS = 4_000L
        const val EXHALE_MS = 6_000L
        const val CYCLE_MS = INHALE_MS + EXHALE_MS // 10s, no holds
        const val TOTAL_BREATHING_MS = BREATHING_CYCLES * CYCLE_MS // 50s
        const val DEFAULT_FOCUS_MS = 20L * 60L * 1000L
        const val DEFAULT_EXCESSIVE_USAGE_MINUTES = 60
        const val MIN_EXCESSIVE_USAGE_MINUTES = 15
        const val MAX_EXCESSIVE_USAGE_MINUTES = 720
    }
}
