package dev.risecircle.shell.feature.auth

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.AcceptedResponse
import dev.risecircle.shell.core.network.AuthApi
import dev.risecircle.shell.core.network.Envelope
import dev.risecircle.shell.core.network.LoginRequest
import dev.risecircle.shell.core.network.MeProfileResponse
import dev.risecircle.shell.core.network.OtpSendRequest
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.PasswordResetConfirmRequest
import dev.risecircle.shell.core.network.PasswordResetRequest
import dev.risecircle.shell.core.network.PasswordResetVerifyRequest
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.network.RegisterRequest
import dev.risecircle.shell.core.network.ResetGrantResponse
import dev.risecircle.shell.core.network.VerifyOtpRequest
import dev.risecircle.shell.core.network.wire
import dev.risecircle.shell.core.session.SessionManager
import java.io.IOException
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext
import retrofit2.Response

@Singleton
class AuthRepository @Inject constructor(
    private val api: AuthApi,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) {

    suspend fun register(
        email: String,
        password: String,
        displayName: String,
        zone: String,
        termsVersion: String,
        adultConfirmed: Boolean
    ): Outcome<AcceptedResponse> = withContext(threads.io) {
        val key = UUID.randomUUID().toString()
        callOnce {
            api.register(
                key,
                RegisterRequest(
                    email = email.trim(),
                    password = password,
                    displayName = displayName.trim(),
                    zone = zone.trim(),
                    termsVersion = termsVersion,
                    adultConfirmed = adultConfirmed
                )
            )
        }
    }

    suspend fun resendVerificationOtp(email: String): Outcome<AcceptedResponse> =
        withContext(threads.io) {
            callOnce { api.sendOtp(OtpSendRequest(email = email.trim(), purpose = "register_verify")) }
        }

    suspend fun verifyEmail(email: String, code: String): Outcome<Unit> =
        withContext(threads.io) {
            callOnce { api.verifyOtp(VerifyOtpRequest(email = email.trim(), code = code.trim())) }
        }

    suspend fun login(email: String, password: String): Outcome<MeProfileResponse> {
        val tokensOutcome = withContext(threads.io) {
            callOnce { api.login(LoginRequest(email = email.trim(), password = password)) }
        }
        return when (tokensOutcome) {
            is Outcome.Received -> sessions.onLoginSuccess(tokensOutcome.value)
            is Outcome.Denied -> tokensOutcome
            is Outcome.Unavailable -> tokensOutcome
            Outcome.Unknown -> Outcome.Unknown
        }
    }

    suspend fun requestPasswordReset(email: String): Outcome<AcceptedResponse> =
        withContext(threads.io) {
            callOnce { api.requestPasswordReset(PasswordResetRequest(email = email.trim())) }
        }

    suspend fun verifyPasswordReset(email: String, code: String): Outcome<ResetGrantResponse> =
        withContext(threads.io) {
            callOnce {
                api.verifyPasswordReset(
                    PasswordResetVerifyRequest(email = email.trim(), code = code.trim())
                )
            }
        }

    suspend fun confirmPasswordReset(resetGrant: String, newPassword: String): Outcome<Unit> =
        withContext(threads.io) {
            callOnce {
                api.confirmPasswordReset(
                    PasswordResetConfirmRequest(resetGrant = resetGrant, newPassword = newPassword)
                )
            }
        }

    suspend fun logout(allDevices: Boolean) = sessions.logout(allDevices)

    suspend fun refreshProfile(): Outcome<MeProfileResponse> = sessions.fetchProfile()

    private suspend fun <T : Any> callOnce(send: suspend () -> Response<T>): Outcome<T> {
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
