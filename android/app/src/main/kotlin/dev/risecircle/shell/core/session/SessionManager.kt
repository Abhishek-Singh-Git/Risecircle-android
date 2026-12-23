package dev.risecircle.shell.core.session

import android.content.Context
import androidx.work.WorkManager
import dagger.Binds
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.AuthApi
import dev.risecircle.shell.core.network.CirclesApi
import dev.risecircle.shell.core.network.Envelope
import dev.risecircle.shell.core.network.MeProfileResponse
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.network.ProtectedAuthApi
import dev.risecircle.shell.core.network.RefreshRequest
import dev.risecircle.shell.core.network.SafetyApi
import dev.risecircle.shell.core.network.SessionTokensResponse
import dev.risecircle.shell.core.network.createAuthApi
import dev.risecircle.shell.core.network.createCirclesApi
import dev.risecircle.shell.core.network.createProtectedAuthApi
import dev.risecircle.shell.core.network.createSafetyApi
import dev.risecircle.shell.core.network.wire
import dev.risecircle.shell.core.storage.PrivateStore
import java.io.IOException
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrl
import retrofit2.Response

sealed interface SessionState {
    data object Restoring : SessionState
    data class SignedOut(
        val notice: String? = null,
        val pendingRemoteLogout: Boolean = false
    ) : SessionState

    data class Authenticated(
        val profile: MeProfileResponse,
        val sessionId: String
    ) : SessionState
}

fun interface SignOutCleanup {
    suspend fun purgePendingActivity(owner: SessionState.Authenticated)
}

interface LocalAccountCleaner {
    suspend fun clearAll()
}

@Singleton
class AndroidLocalAccountCleaner @Inject constructor(
    @ApplicationContext private val context: Context,
    private val threads: AppDispatchers
) : LocalAccountCleaner {
    override suspend fun clearAll() = withContext(threads.io) {
        runCatching { WorkManager.getInstance(context).cancelAllWork() }
        val db = PrivateStore.open(context, "risecircle.db")
        try {
            db.clearAllTables()
        } finally {
            db.close()
        }
    }
}

@Singleton
class SessionManager internal constructor(
    private val authApi: AuthApi,
    private val protectedApi: ProtectedAuthApi,
    private val vault: RefreshVault,
    private val cleaner: LocalAccountCleaner,
    private val threads: AppDispatchers,
    private val purgeOnLogout: suspend (SessionState.Authenticated) -> Unit = {},
    private val scheduleLogout: (String?) -> Unit = {}
) {
    private val transitions = Mutex()
    private val refreshMutex = Mutex()
    private val _state = MutableStateFlow<SessionState>(SessionState.Restoring)
    val state: StateFlow<SessionState> = _state.asStateFlow()

    @Volatile private var accessToken: String? = null
    @Volatile private var sessionId: String? = null
    @Volatile private var generation: Long = 0L

    // A retry can use only the original, memory-only access credential. Never persist it in WorkManager.
    private class LogoutAttempt(val token: String, val allDevices: Boolean) {
        val id = UUID.randomUUID().toString()
    }
    private var pending: LogoutAttempt? = null
    @Volatile private var accountEpoch = 0L

    internal suspend fun onLoginSuccess(tokens: SessionTokensResponse): Outcome<MeProfileResponse> =
        transitions.withLock {
            refreshMutex.withLock {
                accountEpoch++
                vault.saveRefreshToken(tokens.refreshToken)
                accessToken = tokens.accessToken
                sessionId = tokens.sessionId
                generation++
            }
            verifyLogin(tokens)
        }

    private suspend fun verifyLogin(tokens: SessionTokensResponse): Outcome<MeProfileResponse> {
        return when (val profile = fetchProfile()) {
            is Outcome.Received -> {
                pending = null
                if (vault.isPendingRemoteLogout()) {
                    withContext(threads.io) { scheduleLogout(null) }
                    vault.setPendingRemoteLogout(false)
                }
                _state.value = SessionState.Authenticated(profile.value, tokens.sessionId)
                profile
            }
            is Outcome.Denied -> {
                clearLocalOnly(notice = "Session could not be verified. Please sign in again.")
                profile
            }
            is Outcome.Unavailable, Outcome.Unknown -> {
                clearLocalOnly(notice = "Could not verify your account right now.")
                profile
            }
        }
    }

    suspend fun restoreSession() = transitions.withLock {
        if (_state.value != SessionState.Restoring) return@withLock
        try {
            restoreOnce()
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            accessToken = null
            sessionId = null
            _state.value = SessionState.SignedOut("Session unavailable. Please sign in again.")
        }
    }

    private suspend fun restoreOnce() {
        val pendingLogout = vault.isPendingRemoteLogout()
        val storedRefresh = vault.readRefreshToken()
        if (pendingLogout || storedRefresh == null) {
            _state.value = SessionState.SignedOut(
                notice = if (pendingLogout) {
                    "Signed out on this device. Remote logout could not be confirmed."
                } else null,
                pendingRemoteLogout = pendingLogout
            )
            return
        }
        val refreshed = refreshSingleFlight(generation, accountEpoch)
        if (refreshed == null) {
            _state.value = SessionState.SignedOut(
                notice = "Your session ended. Please sign in again.",
                pendingRemoteLogout = pendingLogout
            )
            return
        }
        when (val profile = fetchProfile()) {
            is Outcome.Received -> {
                val sid = sessionId ?: ""
                _state.value = SessionState.Authenticated(profile.value, sid)
            }
            else -> {
                clearLocalOnly(notice = "Please sign in again.")
            }
        }
    }

    suspend fun fetchProfile(): Outcome<MeProfileResponse> =
        withAuthenticatedCall { token -> protectedApi.me("Bearer $token") }

    suspend fun <T : Any> withAuthenticatedCall(
        call: suspend (accessToken: String) -> Response<T>
    ): Outcome<T> = withContext(threads.io) {
        val (epoch, currentToken, currentGen) = refreshMutex.withLock {
            Triple(accountEpoch, accessToken, generation)
        }
        if (_state.value is SessionState.SignedOut && currentToken == null) {
            return@withContext Outcome.Denied(401, Problem.UNAUTHORIZED)
        }
        val tokenToUse = currentToken ?: refreshSingleFlight(currentGen, epoch)
            ?: return@withContext Outcome.Denied(401, Problem.UNAUTHORIZED)

        val unauthorized = Outcome.Denied(401, Problem.UNAUTHORIZED)
        if (epoch != accountEpoch) return@withContext unauthorized
        val first = executeOnce { call(tokenToUse) }
        if (epoch != accountEpoch) return@withContext unauthorized
        if (first !is Outcome.Denied || first.status != 401) {
            return@withContext first
        }

        val nextToken = refreshSingleFlight(currentGen, epoch)
            ?: return@withContext Outcome.Denied(401, Problem.UNAUTHORIZED)

        val replayed = executeOnce { call(nextToken) }
        if (epoch != accountEpoch) return@withContext unauthorized
        if (replayed is Outcome.Denied && replayed.status == 401) {
            refreshMutex.withLock {
                if (epoch == accountEpoch) clearLocalOnly(notice = "Session expired. Please sign in again.")
            }
        }
        replayed
    }

    private suspend fun refreshSingleFlight(failedGeneration: Long, epoch: Long): String? =
        refreshMutex.withLock {
            if (epoch != accountEpoch) return@withLock null
            if (generation != failedGeneration && accessToken != null) {
                return@withLock accessToken
            }
            val currentRefresh = vault.readRefreshToken() ?: run {
                clearLocalOnly(notice = "Session expired. Please sign in again.")
                return@withLock null
            }
            // Never resend old refresh credentials on lost response or error.
            vault.clearRefreshToken()
            accessToken = null
            val response = try {
                authApi.refresh(RefreshRequest(currentRefresh))
            } catch (_: IOException) {
                clearLocalOnly(notice = "Connection lost during refresh. Please sign in again.")
                return@withLock null
            } catch (_: IllegalArgumentException) {
                clearLocalOnly(notice = "Invalid refresh response. Please sign in again.")
                return@withLock null
            }
            if (response.isSuccessful) {
                val body = response.body() ?: run {
                    clearLocalOnly(notice = "Session expired. Please sign in again.")
                    return@withLock null
                }
                vault.saveRefreshToken(body.refreshToken)
                accessToken = body.accessToken
                sessionId = body.sessionId
                generation += 1L
                return@withLock body.accessToken
            }
            response.errorBody()?.close()
            clearLocalOnly(notice = "Session expired. Please sign in again.")
            null
        }

    suspend fun logout(allDevices: Boolean): Unit = transitions.withLock {
        // Local sign-out and scheduling must survive the owner screen leaving composition.
        withContext(NonCancellable + threads.io) {
            val former = state.value as? SessionState.Authenticated
            val attempt = refreshMutex.withLock {
                val original = accessToken
                vault.setPendingRemoteLogout(true)
                clearLocalOnly(notice = null)
                original?.let { LogoutAttempt(it, allDevices) }
            }
            pending = attempt
            showPendingLogout(retryable = attempt != null)
            if (attempt != null) scheduleLogout(attempt.id)
            // Explicit sign-out only. A conflated UI notice cannot distinguish this from expiry.
            if (former != null) {
                try {
                    purgeOnLogout(former)
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    // A local storage failure must never prevent the server sign-out attempt.
                }
            }
            if (attempt != null && tryLogout(attempt) != LogoutResult.RETRY) scheduleLogout(null)
        }
    }

    internal suspend fun retryLogout(id: String): LogoutResult = transitions.withLock {
        val attempt = pending
        when {
            attempt == null && vault.isPendingRemoteLogout() -> LogoutResult.UNCONFIRMED
            attempt == null || attempt.id != id -> LogoutResult.OBSOLETE
            else -> tryLogout(attempt)
        }
    }

    private suspend fun tryLogout(attempt: LogoutAttempt): LogoutResult {
        val header = "Bearer " + attempt.token
        val result = executeOnce {
            if (attempt.allDevices) protectedApi.logoutAll(header) else protectedApi.logout(header)
        }
        return when (result) {
            is Outcome.Received -> {
                pending = null
                vault.setPendingRemoteLogout(false)
                _state.value = SessionState.SignedOut(
                    notice = if (attempt.allDevices) "Signed out of all devices." else "Signed out."
                )
                LogoutResult.CONFIRMED
            }
            is Outcome.Denied -> {
                pending = null
                showPendingLogout(retryable = false)
                LogoutResult.UNCONFIRMED
            }
            is Outcome.Unavailable, Outcome.Unknown -> LogoutResult.RETRY
        }
    }

    private fun showPendingLogout(retryable: Boolean) {
        _state.value = SessionState.SignedOut(
            notice = if (retryable) "Signed out here. Remote logout is pending."
                else "Signed out here. Remote logout could not be confirmed.",
            pendingRemoteLogout = true
        )
    }

    internal suspend fun clearLocalAfterDeletion(notice: String) {
        clearLocalOnly(notice = notice)
    }

    private suspend fun clearLocalOnly(notice: String?) {
        accountEpoch++
        accessToken = null
        sessionId = null
        generation += 1L
        vault.clearRefreshToken()
        cleaner.clearAll()
        _state.value = SessionState.SignedOut(notice = notice)
    }

    private suspend fun <T : Any> executeOnce(send: suspend () -> Response<T>): Outcome<T> {
        val response = try {
            send()
        } catch (_: IOException) {
            return Outcome.Unknown
        } catch (_: IllegalArgumentException) {
            return Outcome.Unknown
        }
        if (response.isSuccessful) {
            @Suppress("UNCHECKED_CAST")
            return Outcome.Received(response.body() ?: (Unit as T))
        }
        val code = response.code()
        val problem = response.errorBody()?.use {
            try {
                wire.decodeFromString<Envelope>(it.string()).error.problem
            } catch (_: Exception) {
                Problem.UNAVAILABLE
            }
        } ?: Problem.UNAVAILABLE
        return when {
            code == 429 -> Outcome.Unavailable(
                response.headers()["Retry-After"]?.toLongOrNull()?.coerceAtLeast(1L)
            )
            code in 400..499 -> Outcome.Denied(code, problem)
            else -> Outcome.Unavailable(
                response.headers()["Retry-After"]?.toLongOrNull()?.coerceAtLeast(1L)
            )
        }
    }
}

@Module
@InstallIn(SingletonComponent::class)
abstract class SessionBindingsModule {
    @Binds abstract fun bindRefreshVault(impl: KeystoreRefreshVault): RefreshVault
    @Binds abstract fun bindAccountCleaner(impl: AndroidLocalAccountCleaner): LocalAccountCleaner
}

@Module
@InstallIn(SingletonComponent::class)
object SessionModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideAuthApi(): AuthApi = createAuthApi(defaultOrigin, allowTestLoopback = true)

    @Provides
    @Singleton
    fun provideProtectedAuthApi(): ProtectedAuthApi =
        createProtectedAuthApi(defaultOrigin, allowTestLoopback = true)

    @Provides
    @Singleton
    fun provideCirclesApi(): CirclesApi = createCirclesApi(defaultOrigin, allowTestLoopback = true)

    @Provides
    @Singleton
    fun provideSafetyApi(): SafetyApi = createSafetyApi(defaultOrigin, allowTestLoopback = true)

    @Provides
    @Singleton
    fun provideSessionManager(
        authApi: AuthApi,
        protectedApi: ProtectedAuthApi,
        vault: RefreshVault,
        cleaner: LocalAccountCleaner,
        threads: AppDispatchers,
        cleanup: SignOutCleanup,
        @ApplicationContext context: Context
    ): SessionManager = SessionManager(
        authApi, protectedApi, vault, cleaner, threads, purgeOnLogout = cleanup::purgePendingActivity
    ) { id ->
        RemoteLogoutWorker.schedule(context, id)
    }
}
