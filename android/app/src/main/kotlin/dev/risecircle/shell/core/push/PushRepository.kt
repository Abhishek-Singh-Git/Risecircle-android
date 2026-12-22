package dev.risecircle.shell.core.push

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext

private val Context.pushPrefs: DataStore<Preferences> by preferencesDataStore(name = "push_device")

@Singleton
class PushRepository @Inject constructor(
    @ApplicationContext private val context: Context,
    private val api: PushApi,
    private val sessions: SessionManager,
    private val dispatchers: AppDispatchers
) {
    private val keyInstallation = stringPreferencesKey("installation_id")
    private val keyLastToken = stringPreferencesKey("last_fcm_token")
    private val keyLastSession = stringPreferencesKey("last_session_id")

    suspend fun installationId(): String = withContext(dispatchers.io) {
        val current = context.pushPrefs.data.first()[keyInstallation]
        if (!current.isNullOrBlank()) {
            return@withContext current
        }
        val generated = UUID.randomUUID().toString()
        context.pushPrefs.edit { prefs ->
            prefs[keyInstallation] = generated
        }
        generated
    }

    suspend fun bindToken(token: String): Outcome<DeviceBindingResponse> {
        val sessionState = sessions.state.value
        if (sessionState !is SessionState.Authenticated) {
            return Outcome.Unknown
        }
        val inst = installationId()
        val previousSession = withContext(dispatchers.io) {
            context.pushPrefs.data.first()[keyLastSession]
        }
        if (previousSession != null && previousSession != sessionState.sessionId) {
            // Clear any prior account notification state before rebinding a new account.
            withContext(dispatchers.io) {
                val nm = context.getSystemService(android.app.NotificationManager::class.java)
                nm?.cancelAll()
            }
        }
        val outcome = sessions.withAuthenticatedCall { accessToken ->
            api.bindDevice("Bearer $accessToken", inst, DeviceBindRequest(token = token))
        }
        if (outcome is Outcome.Received && sessions.state.value == sessionState) {
            withContext(dispatchers.io) {
                context.pushPrefs.edit { prefs ->
                    prefs.remove(keyLastToken)
                    prefs[keyLastSession] = sessionState.sessionId
                }
            }
        }
        return outcome
    }

    suspend fun clearLocalPushState() = withContext(dispatchers.io) {
        context.pushPrefs.edit { prefs ->
            prefs.remove(keyLastToken)
            prefs.remove(keyLastSession)
        }
        val nm = context.getSystemService(android.app.NotificationManager::class.java)
        nm?.cancelAll()
    }

    suspend fun unbindCurrentDevice(): Outcome<Unit> {
        val inst = installationId()
        val outcome = sessions.withAuthenticatedCall { token ->
            api.unbindDevice("Bearer $token", inst)
        }
        clearLocalPushState()
        return outcome
    }

    suspend fun reconcileFromHint(eventId: String?, category: String?): Boolean {
        val active = sessions.state.value as? SessionState.Authenticated ?: return true
        val prefsOutcome = sessions.withAuthenticatedCall { token ->
            api.getPreferences("Bearer $token")
        }
        val inboxOutcome = sessions.withAuthenticatedCall { token ->
            api.listInbox("Bearer $token", limit = 20)
        }
        if (prefsOutcome is Outcome.Unavailable || inboxOutcome is Outcome.Unavailable) {
            return false
        }
        if (prefsOutcome !is Outcome.Received || inboxOutcome !is Outcome.Received) {
            return true
        }

        val enabledCategories = prefsOutcome.value.items
            .filter { it.pushEnabled }
            .map { it.category }
            .toSet()

        val unread = inboxOutcome.value.currentItems().filter { it.readAt == null }
        val target = unread.firstOrNull { item ->
            (category == null || item.category == category) && item.category in enabledCategories
        }
        if (target != null && sessions.state.value == active) {
            NotificationChannels.showVerifiedUpdate(
                context = context,
                // The hint event and inbox row have distinct IDs.
                eventId = target.id,
                category = target.category,
                summary = target.summary
            )
        }
        return true
    }
}
