package dev.risecircle.shell.feature.recovery

import java.util.UUID
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Pure monotonic-clock recovery engine for S42.
 * - Voluntary breathing: 5 cycles x (4s inhale + 6s exhale), no holds.
 * - Focus timer: defaults to 20 min with pause/cancel.
 * - At most 1 automatic prompt per local date.
 * - Device-private, unverified, unscored, zero medical claims.
 */
class RecoveryController(
    private val monotonicClockMs: () -> Long,
    private val bootCountProvider: () -> Long = { 1L }
) {
    private val _state = MutableStateFlow<RecoveryState>(RecoveryState.Idle)
    val state: StateFlow<RecoveryState> = _state.asStateFlow()

    private val _offer = MutableStateFlow<RecoveryOffer?>(null)
    val offer: StateFlow<RecoveryOffer?> = _offer.asStateFlow()

    private var lastAutoPromptDate: String? = null
    private var savedBootCount: Long? = null

    fun maybeOfferAutomatic(
        source: RecoverySource,
        localDate: String,
        observedUsageMinutes: Int? = null,
        excessiveThresholdMinutes: Int = RecoveryState.DEFAULT_EXCESSIVE_USAGE_MINUTES
    ): RecoveryOffer? {
        if (source == RecoverySource.VOLUNTARY) return null
        if (lastAutoPromptDate == localDate) return null
        if (source == RecoverySource.EXCESSIVE_USAGE) {
            val clamped = excessiveThresholdMinutes.coerceIn(
                RecoveryState.MIN_EXCESSIVE_USAGE_MINUTES,
                RecoveryState.MAX_EXCESSIVE_USAGE_MINUTES
            )
            if (observedUsageMinutes == null || observedUsageMinutes < clamped) return null
        }
        val prompt = when (source) {
            RecoverySource.EXCESSIVE_USAGE ->
                "You reached your screen time threshold. Take a breathing break or try 20 minutes of focus?"
            RecoverySource.DISTRACTION_LAPSE ->
                "Take a calm 50-second breathing break or start a 20-minute focus block."
            RecoverySource.FAILED_GOAL ->
                "Want a fresh start with a short breathing or focus session?"
            RecoverySource.VOLUNTARY -> ""
        }
        val created = RecoveryOffer(source = source, date = localDate, promptText = prompt)
        lastAutoPromptDate = localDate
        _offer.value = created
        return created
    }

    fun dismissOffer() {
        _offer.value = null
    }

    fun startBreathing(reducedMotion: Boolean = false) {
        _offer.value = null
        val now = monotonicClockMs()
        savedBootCount = bootCountProvider()
        _state.value = RecoveryState.Breathing(
            sessionId = UUID.randomUUID().toString(),
            startedElapsedMs = now,
            cycleIndex = 1,
            phase = BreathingPhase.INHALE,
            secondsRemainingInPhase = 4,
            reducedMotion = reducedMotion
        )
    }

    fun startFocus(durationMs: Long = RecoveryState.DEFAULT_FOCUS_MS) {
        _offer.value = null
        val now = monotonicClockMs()
        savedBootCount = bootCountProvider()
        _state.value = RecoveryState.FocusTimer(
            sessionId = UUID.randomUUID().toString(),
            startedElapsedMs = now,
            targetDurationMs = durationMs.coerceAtLeast(60_000L),
            remainingMs = durationMs.coerceAtLeast(60_000L)
        )
    }

    /** Recomputes breathing phase or focus countdown from monotonic elapsed time or detects reboot. */
    fun tick() {
        val cur = _state.value
        val currentBoot = bootCountProvider()
        if (savedBootCount != null && currentBoot != savedBootCount) {
            if (cur is RecoveryState.FocusTimer) {
                _state.value = cur.copy(paused = true, rebootRestartPrompt = true)
                return
            } else if (cur is RecoveryState.Breathing) {
                _state.value = RecoveryState.Idle
                return
            }
        }

        val now = monotonicClockMs()
        when (cur) {
            is RecoveryState.Breathing -> {
                if (cur.pausedElapsedMs != null) return
                val elapsed = (now - cur.startedElapsedMs).coerceAtLeast(0L)
                if (elapsed >= RecoveryState.TOTAL_BREATHING_MS) {
                    _state.value = RecoveryState.Completed(kind = "breathing")
                    return
                }
                val cycleIdx = (elapsed / RecoveryState.CYCLE_MS).toInt() + 1
                val inCycle = elapsed % RecoveryState.CYCLE_MS
                val phase = if (inCycle < RecoveryState.INHALE_MS) BreathingPhase.INHALE else BreathingPhase.EXHALE
                val remMs = if (phase == BreathingPhase.INHALE) {
                    RecoveryState.INHALE_MS - inCycle
                } else {
                    RecoveryState.CYCLE_MS - inCycle
                }
                val remSec = ((remMs + 999L) / 1000L).toInt().coerceAtLeast(1)
                _state.value = cur.copy(
                    cycleIndex = cycleIdx.coerceIn(1, RecoveryState.BREATHING_CYCLES),
                    phase = phase,
                    secondsRemainingInPhase = remSec
                )
            }
            is RecoveryState.FocusTimer -> {
                if (cur.paused) return
                val elapsed = (now - cur.startedElapsedMs).coerceAtLeast(0L)
                val rem = (cur.targetDurationMs - elapsed).coerceAtLeast(0L)
                if (rem == 0L) {
                    _state.value = RecoveryState.Completed(kind = "focus")
                } else {
                    _state.value = cur.copy(remainingMs = rem)
                }
            }
            else -> Unit
        }
    }

    internal fun restore(marker: PersistedRecoveryMarker, reduced: Boolean) {
        lastAutoPromptDate = marker.lastAutoPromptDate
        val id = marker.sessionId ?: return
        savedBootCount = marker.bootCount
        val start = marker.phaseStartElapsedMs
        if (start < 0 || marker.targetDurationMs <= 0) return
        val pausedAt = marker.pausedAtMs
        _state.value = if (marker.targetDurationMs == RecoveryState.TOTAL_BREATHING_MS) {
            RecoveryState.Breathing(id, start, cycleIndex = 1, phase = BreathingPhase.INHALE,
                secondsRemainingInPhase = 4, reducedMotion = reduced)
        } else {
            RecoveryState.FocusTimer(id, start, marker.targetDurationMs, marker.targetDurationMs)
        }
        if (marker.bootCount < 0 || marker.bootCount != bootCountProvider() || monotonicClockMs() < start) {
            val focus = _state.value as? RecoveryState.FocusTimer
            _state.value = focus?.copy(paused = true, rebootRestartPrompt = true) ?: RecoveryState.Idle
            return
        }
        if (pausedAt != null) {
            val elapsed = (pausedAt - start).coerceAtLeast(0L)
            when (val current = _state.value) {
                is RecoveryState.FocusTimer -> _state.value = current.copy(paused = true,
                    remainingMs = (current.targetDurationMs - elapsed).coerceAtLeast(0L))
                is RecoveryState.Breathing -> {
                    val inCycle = elapsed % RecoveryState.CYCLE_MS
                    val inhale = inCycle < RecoveryState.INHALE_MS
                    val end = if (inhale) RecoveryState.INHALE_MS else RecoveryState.CYCLE_MS
                    _state.value = current.copy(pausedElapsedMs = pausedAt,
                        cycleIndex = (elapsed / RecoveryState.CYCLE_MS).toInt() + 1,
                        phase = if (inhale) BreathingPhase.INHALE else BreathingPhase.EXHALE,
                        secondsRemainingInPhase = ((end - inCycle + 999L) / 1000L).toInt())
                }
                else -> Unit
            }
        }
        tick()
    }

    internal fun resume() {
        val now = monotonicClockMs()
        when (val current = _state.value) {
            is RecoveryState.Breathing -> current.pausedElapsedMs?.let { pausedAt ->
                _state.value = current.copy(startedElapsedMs = now - (pausedAt - current.startedElapsedMs),
                    pausedElapsedMs = null)
            }
            is RecoveryState.FocusTimer -> if (current.paused && !current.rebootRestartPrompt) {
                _state.value = current.copy(paused = false, startedElapsedMs = now -
                    (current.targetDurationMs - current.remainingMs))
            }
            else -> Unit
        }
        tick()
    }

    fun pause() {
        tick()
        val cur = _state.value
        val now = monotonicClockMs()
        if (cur is RecoveryState.Breathing && cur.pausedElapsedMs == null) {
            _state.value = cur.copy(pausedElapsedMs = now)
        } else if (cur is RecoveryState.FocusTimer && !cur.paused) {
            tick()
            val updated = _state.value as? RecoveryState.FocusTimer ?: return
            _state.value = updated.copy(paused = true)
        }
    }

    fun cancel() {
        _state.value = RecoveryState.Idle
        savedBootCount = null
    }
}
