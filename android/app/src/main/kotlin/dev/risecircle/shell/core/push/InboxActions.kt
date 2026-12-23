package dev.risecircle.shell.core.push

import android.content.Context
import dagger.Module
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.appOrigin
import dev.risecircle.shell.core.network.originRetrofit
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.time.Instant
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.Serializable
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path

@Serializable
internal data class PreferenceUpdate(val items: List<NotificationPrefItem>)

internal interface InboxWrites {
    @PUT("/v1/me/notification-preferences")
    suspend fun update(
        @Header("Authorization") authorization: String,
        @Body body: PreferenceUpdate
    ): Response<PreferencesResponse>

    @POST("/v1/inbox/{item_id}/read")
    suspend fun markRead(
        @Header("Authorization") authorization: String,
        @Path("item_id") id: String
    ): Response<Unit>
}

@Module
@InstallIn(SingletonComponent::class)
internal object InboxModule {
    @Provides
    @Singleton
    fun provideInboxWrites(): InboxWrites =
        originRetrofit(appOrigin, transfer = false).create(InboxWrites::class.java)
}

internal fun inboxId(raw: String?): String? {
    if (raw == null || raw.length != 36) return null
    return runCatching { UUID.fromString(raw).toString() }.getOrNull()?.takeIf { it == raw }
}

internal fun InboxResponse.currentItems(): List<InboxItem> {
    val now = runCatching { Instant.parse(serverTime) }.getOrNull() ?: return emptyList()
    return items.filter {
        inboxId(it.id) != null && runCatching {
            Instant.parse(it.createdAt) <= now && Instant.parse(it.expiresAt) > now
        }.getOrDefault(false)
    }.distinctBy { it.id }
}

internal data class InboxTarget(val sessionId: String, val itemId: String)

@Singleton
internal class InboxActions(
    private val sessions: SessionManager,
    private val reads: PushApi,
    private val writes: InboxWrites,
    private val dismiss: (String) -> Unit = {}
) {
    @Inject constructor(
        sessions: SessionManager, reads: PushApi, writes: InboxWrites,
        @ApplicationContext context: Context
    ) : this(sessions, reads, writes, { id -> NotificationChannels.dismiss(context, id) })

    private val target = MutableStateFlow<InboxTarget?>(null)
    val pendingTarget = target.asStateFlow()

    suspend fun preferences() = sessions.withAuthenticatedCall { token ->
        reads.getPreferences("Bearer $token")
    }

    suspend fun updatePreferences(items: List<NotificationPrefItem>) =
        sessions.withAuthenticatedCall { token ->
            writes.update("Bearer $token", PreferenceUpdate(items))
        }

    suspend fun list() = sessions.withAuthenticatedCall { token ->
        reads.listInbox("Bearer $token", limit = 50)
    }

    suspend fun markRead(itemId: String): Outcome<Unit> {
        val id = requireNotNull(inboxId(itemId))
        val outcome = sessions.withAuthenticatedCall { token -> writes.markRead("Bearer $token", id) }
        if (outcome is Outcome.Received) dismiss(id)
        return outcome
    }

    // The exported activity receives an untrusted identifier. Never mutate read state on a tap.
    suspend fun resolveTap(id: String) {
        target.value = null
        val session = sessions.state.value as? SessionState.Authenticated ?: return
        val itemId = inboxId(id) ?: return
        val page = list()
        if (page is Outcome.Received && page.value.currentItems().any { it.id == itemId } &&
            sessions.state.value == session
        ) {
            target.value = InboxTarget(session.sessionId, itemId)
        }
    }

    fun clearTarget() {
        target.value = null
    }
}
