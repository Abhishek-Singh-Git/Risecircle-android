package dev.risecircle.shell.feature.recovery

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.storage.PrivateRecords
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

private val Context.recoveryPrefs by preferencesDataStore(name = "recovery_private")

@Serializable
data class PersistedRecoveryMarker(
    val sessionId: String?,
    val phaseStartElapsedMs: Long,
    val targetDurationMs: Long,
    val bootCount: Long,
    val lastAutoPromptDate: String?,
    val excessiveUsageThresholdMinutes: Int,
    val pausedAtMs: Long? = null,
    val ownerSession: String? = null
)

/** Device-private recovery state store. Purged on logout; never sent over network. */
@Singleton
class RecoveryStore @Inject constructor(
    @ApplicationContext private val context: Context,
    private val dispatchers: AppDispatchers
) {
    private val key = stringPreferencesKey("sealed_marker")

    private fun empty() = PersistedRecoveryMarker(null, 0L, 0L, -1L, null,
        RecoveryState.DEFAULT_EXCESSIVE_USAGE_MINUTES)

    private fun decode(value: String?): PersistedRecoveryMarker = if (value == null) empty()
        else Json.decodeFromString(PrivateRecords.read("recovery", value))

    suspend fun load(): PersistedRecoveryMarker = withContext(dispatchers.io) {
        decode(context.recoveryPrefs.data.first()[key])
    }

    internal suspend fun forSession(owner: String): PersistedRecoveryMarker =
        load().takeIf { it.ownerSession == owner } ?: empty().copy(ownerSession = owner)

    private suspend fun edit(transform: (PersistedRecoveryMarker) -> PersistedRecoveryMarker) =
        withContext(dispatchers.io) {
            context.recoveryPrefs.edit { prefs ->
                val next = transform(decode(prefs[key]))
                prefs.clear()
                prefs[key] = PrivateRecords.seal("recovery", Json.encodeToString(next))
            }
            Unit
        }

    internal suspend fun record(owner: String, state: RecoveryState, boot: Long) = edit { old ->
        val base = if (old.ownerSession == owner) old else empty().copy(ownerSession = owner)
        when (state) {
            is RecoveryState.Breathing -> base.copy(sessionId = state.sessionId,
                phaseStartElapsedMs = state.startedElapsedMs, targetDurationMs = RecoveryState.TOTAL_BREATHING_MS,
                bootCount = boot, pausedAtMs = state.pausedElapsedMs)
            is RecoveryState.FocusTimer -> if (state.rebootRestartPrompt) base else base.copy(
                sessionId = state.sessionId, phaseStartElapsedMs = state.startedElapsedMs,
                targetDurationMs = state.targetDurationMs, bootCount = boot,
                pausedAtMs = if (state.paused) state.startedElapsedMs + state.targetDurationMs - state.remainingMs else null)
            else -> base.copy(sessionId = null, phaseStartElapsedMs = 0L, targetDurationMs = 0L, pausedAtMs = null)
        }
    }

    internal suspend fun threshold(owner: String, minutes: Int) = edit {
        require(minutes in 15..720)
        (if (it.ownerSession == owner) it else empty().copy(ownerSession = owner))
            .copy(excessiveUsageThresholdMinutes = minutes)
    }

    internal suspend fun claimPrompt(owner: String, date: String, minutes: Int): Boolean =
        claimOnce(owner, date) { minutes >= it.excessiveUsageThresholdMinutes }

    internal suspend fun claimClosedDayPrompt(owner: String, date: String): Boolean =
        claimOnce(owner, date) { true }

    private suspend fun claimOnce(
        owner: String, date: String, eligible: (PersistedRecoveryMarker) -> Boolean
    ): Boolean {
        var show = false
        edit { current ->
            val marker = if (current.ownerSession == owner) current else empty().copy(ownerSession = owner)
            show = marker.lastAutoPromptDate != date && eligible(marker) &&
                marker.sessionId == null
            if (show) marker.copy(lastAutoPromptDate = date) else marker
        }
        return show
    }

    suspend fun saveSession(sessionId: String, startElapsedMs: Long, targetMs: Long, bootCount: Long) =
        edit { it.copy(sessionId = sessionId, phaseStartElapsedMs = startElapsedMs, targetDurationMs = targetMs,
            bootCount = bootCount, pausedAtMs = null) }

    suspend fun markAutoPromptShown(date: String) = edit { it.copy(lastAutoPromptDate = date) }

    suspend fun clearSession() = edit {
        it.copy(sessionId = null, phaseStartElapsedMs = 0L, targetDurationMs = 0L, pausedAtMs = null)
    }

    suspend fun purgeAllOnLogout() = withContext(dispatchers.io) {
        context.recoveryPrefs.edit { it.clear() }
        Unit
    }
}
