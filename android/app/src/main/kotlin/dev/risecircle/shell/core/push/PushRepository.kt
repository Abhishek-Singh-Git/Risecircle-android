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
import java.time.Instant
import java.time.ZoneId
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

    private val bindingStarted = stringPreferencesKey("binding_started_at")
    private fun alertCursor(category: String) = stringPreferencesKey("alerted_at_$category")

    suspend fun installationId(): String = withContext(dispatchers.io) {
        val stored = context.pushPrefs.edit { prefs ->
            if (prefs[keyInstallation].isNullOrBlank()) prefs[keyInstallation] = UUID.randomUUID().toString()
        }
        checkNotNull(stored[keyInstallation])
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
            if (sessions.state.value != sessionState) throw java.io.IOException("Session changed")
            api.bindDevice("Bearer $accessToken", inst, DeviceBindRequest(token = token))
        }
        if (outcome is Outcome.Received && sessions.state.value == sessionState) {
            withContext(dispatchers.io) {
                context.pushPrefs.edit { prefs ->
                    if (sessions.state.value != sessionState) return@edit
                    if (prefs[keyLastSession] != sessionState.sessionId || prefs[bindingStarted] == null) {
                        alertCategories.forEach { prefs.remove(alertCursor(it)) }
                        prefs[bindingStarted] = outcome.value.updatedAt
                    }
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
            prefs.remove(bindingStarted)
            alertCategories.forEach { prefs.remove(alertCursor(it)) }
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
        if (eventId != null && inboxId(eventId) == null) return true
        val prefsOutcome = sessions.withAuthenticatedCall { token ->
            api.getPreferences("Bearer $token")
        }
        if (sessions.state.value != active) return true
        val inboxOutcome = sessions.withAuthenticatedCall { token ->
            api.listInbox("Bearer $token", limit = 50)
        }
        if (sessions.state.value != active) return true
        if (prefsOutcome is Outcome.Unavailable || inboxOutcome is Outcome.Unavailable) return false
        if (prefsOutcome !is Outcome.Received || inboxOutcome !is Outcome.Received) return true

        // A full reconciliation has no item identity. Do not turn it into an alert.
        if (eventId == null || category == null || category !in alertCategories) return true
        val target = alertCandidate(inboxOutcome.value, prefsOutcome.value, category, active.profile.zone)
            ?: return true
        // Claim once per session/category, even if two workers receive different hints at once.
        // Store a timestamp only. Do not persist message text, tokens or inbox identifiers.
        var claimed = false
        context.pushPrefs.edit { prefs ->
            if (prefs[keyLastSession] != active.sessionId || sessions.state.value != active) return@edit
            val key = alertCursor(category)
            val after = prefs[key] ?: prefs[bindingStarted] ?: return@edit
            if (!isNewerItem(target, after)) return@edit
            prefs[key] = target.createdAt
            claimed = true
        }
        if (claimed && sessions.state.value == active) {
            NotificationChannels.showVerifiedUpdate(context, target.id, target.category, target.summary)
            if (sessions.state.value != active) NotificationChannels.dismiss(context, target.id)
        }
        return true
    }
}

internal val alertCategories = setOf("membership", "support", "challenges", "chat", "rituals")

internal fun isNewerItem(item: InboxItem, after: String): Boolean =
    runCatching { Instant.parse(item.createdAt) > Instant.parse(after) }.getOrDefault(false)

// The provider event ID is distinct from an inbox ID. The server's inbox is the
// only source of the destination, text and timestamps. Ambiguous hints stay in-app.
internal fun alertCandidate(
    inbox: InboxResponse, preferences: PreferencesResponse, category: String, zone: String
): InboxItem? {
    if (category !in alertCategories) return null
    val choice = preferences.items.singleOrNull { it.category == category } ?: return null
    if (!choice.pushEnabled) return null
    val now = runCatching { Instant.parse(inbox.serverTime) }.getOrNull() ?: return null
    val fresh = inbox.currentItems().filter { item ->
        item.category == category && item.readAt == null &&
            Instant.parse(item.createdAt) > now.minusSeconds(900) // S23 push TTL
    }
    val item = fresh.singleOrNull() ?: return null
    if (choice.quietHoursEnabled) {
        val recipient = runCatching { ZoneId.of(zone) }.getOrNull() ?: return null
        if (now.atZone(recipient).hour !in 8..21 ||
            Instant.parse(item.createdAt).atZone(recipient).hour !in 8..21) return null
    }
    return item
}
