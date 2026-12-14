package dev.risecircle.shell.feature.recovery

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext

private val Context.recoveryPrefs by preferencesDataStore(name = "recovery_private")

data class PersistedRecoveryMarker(
    val sessionId: String?,
    val phaseStartElapsedMs: Long,
    val targetDurationMs: Long,
    val bootCount: Long,
    val lastAutoPromptDate: String?,
    val excessiveUsageThresholdMinutes: Int
)

/** Device-private recovery state store. Purged on logout; never sent over network. */
@Singleton
class RecoveryStore @Inject constructor(
    @ApplicationContext private val context: Context,
    private val dispatchers: AppDispatchers
) {
    private val kSessionId = stringPreferencesKey("session_id")
    private val kPhaseStart = longPreferencesKey("phase_start_elapsed_ms")
    private val kTargetMs = longPreferencesKey("target_duration_ms")
    private val kBootCount = longPreferencesKey("boot_count")
    private val kPromptDate = stringPreferencesKey("last_auto_prompt_date")
    private val kThresholdMin = intPreferencesKey("excessive_usage_threshold_min")

    suspend fun load(): PersistedRecoveryMarker = withContext(dispatchers.io) {
        val prefs = context.recoveryPrefs.data.first()
        PersistedRecoveryMarker(
            sessionId = prefs[kSessionId],
            phaseStartElapsedMs = prefs[kPhaseStart] ?: 0L,
            targetDurationMs = prefs[kTargetMs] ?: 0L,
            bootCount = prefs[kBootCount] ?: -1L,
            lastAutoPromptDate = prefs[kPromptDate],
            excessiveUsageThresholdMinutes = (prefs[kThresholdMin] ?: RecoveryState.DEFAULT_EXCESSIVE_USAGE_MINUTES)
                .coerceIn(RecoveryState.MIN_EXCESSIVE_USAGE_MINUTES, RecoveryState.MAX_EXCESSIVE_USAGE_MINUTES)
        )
    }

    suspend fun saveSession(sessionId: String, startElapsedMs: Long, targetMs: Long, bootCount: Long) =
        withContext(dispatchers.io) {
            context.recoveryPrefs.edit {
                it[kSessionId] = sessionId
                it[kPhaseStart] = startElapsedMs
                it[kTargetMs] = targetMs
                it[kBootCount] = bootCount
            }
            Unit
        }

    suspend fun markAutoPromptShown(date: String) = withContext(dispatchers.io) {
        context.recoveryPrefs.edit { it[kPromptDate] = date }
        Unit
    }

    suspend fun clearSession() = withContext(dispatchers.io) {
        context.recoveryPrefs.edit {
            it.remove(kSessionId)
            it.remove(kPhaseStart)
            it.remove(kTargetMs)
        }
        Unit
    }

    suspend fun purgeAllOnLogout() = withContext(dispatchers.io) {
        context.recoveryPrefs.edit { it.clear() }
        Unit
    }
}
