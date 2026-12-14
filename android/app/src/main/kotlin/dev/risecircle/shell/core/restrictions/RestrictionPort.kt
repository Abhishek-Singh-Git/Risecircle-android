package dev.risecircle.shell.core.restrictions

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Isolated restriction port (S39).
 * Never suspends, covers, or steers another real application; test adapter only until P2.
 */
sealed interface RestrictionState {
    data object Idle : RestrictionState
    data class Active(
        val leaseId: String,
        val appPackage: String,
        val startedElapsedMs: Long,
        val maxDurationMs: Long,
        val serverExpiresEpochMs: Long
    ) : RestrictionState
    data class Released(val reason: String) : RestrictionState
}

interface RestrictionPort {
    fun apply(leaseId: String, appPackage: String, durationSeconds: Long, serverExpiresEpochMs: Long): Boolean
    fun stop(reason: String)
    fun status(): RestrictionState
}

/**
 * Test-only fake restriction adapter. Uses monotonic elapsed time bounded by server expiry.
 * Fails open (releases immediately) on override, expiry, or unknown authority.
 */
class FakeRestrictionAdapter(
    private val monotonicClockMs: () -> Long,
    private val wallClockMs: () -> Long
) : RestrictionPort {

    private val _state = MutableStateFlow<RestrictionState>(RestrictionState.Idle)
    val stateFlow: StateFlow<RestrictionState> = _state.asStateFlow()

    override fun apply(
        leaseId: String,
        appPackage: String,
        durationSeconds: Long,
        serverExpiresEpochMs: Long
    ): Boolean {
        val nowWall = wallClockMs()
        if (durationSeconds !in 60L..1800L || serverExpiresEpochMs <= nowWall) {
            stop("invalid_or_expired_authority")
            return false
        }
        val boundedDurationMs = minOf(durationSeconds * 1000L, serverExpiresEpochMs - nowWall)
        _state.value = RestrictionState.Active(
            leaseId = leaseId,
            appPackage = appPackage,
            startedElapsedMs = monotonicClockMs(),
            maxDurationMs = boundedDurationMs,
            serverExpiresEpochMs = serverExpiresEpochMs
        )
        return true
    }

    override fun stop(reason: String) {
        _state.value = RestrictionState.Released(reason)
    }

    override fun status(): RestrictionState {
        val cur = _state.value
        if (cur is RestrictionState.Active) {
            val elapsed = monotonicClockMs() - cur.startedElapsedMs
            if (elapsed >= cur.maxDurationMs || wallClockMs() >= cur.serverExpiresEpochMs) {
                stop("expired")
            }
        }
        return _state.value
    }

    /** Fails open immediately on unknown authority or revoked grant. */
    fun releaseOnUnknownAuthority() {
        stop("unknown_authority")
    }
}
