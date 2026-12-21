package dev.risecircle.shell.feature.profile.deletion

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Envelope
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.network.wire
import dev.risecircle.shell.core.session.SessionManager
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class DeletionRepository @Inject constructor(
    private val api: DeletionApi,
    private val sessions: SessionManager,
    private val pushCleaner: PushStateCleaner,
    private val threads: AppDispatchers
) {
    suspend fun fetchImpact(): Outcome<DeletionImpactDto> =
        sessions.withAuthenticatedCall { token ->
            api.getDeletionImpact("Bearer $token")
        }

    suspend fun submitDeletion(password: String): Outcome<DeletionReceiptDto> {
        val outcome = sessions.withAuthenticatedCall { token ->
            api.requestDeletion("Bearer $token", DeletionRequestDto(password = password))
        }
        if (outcome is Outcome.Received) {
            pushCleaner.clearPushState()
            sessions.clearLocalAfterDeletion(
                notice = "Account deletion accepted. Local data on this device has been cleared."
            )
        }
        return outcome
    }

    suspend fun checkErasureStatus(receiptToken: String): Outcome<DeletionReceiptDto> =
        withContext(threads.io) {
            val response = try {
                api.getErasureStatus(receiptToken)
            } catch (_: IOException) {
                return@withContext Outcome.Unavailable()
            } catch (_: IllegalArgumentException) {
                return@withContext Outcome.Unknown
            }
            if (response.isSuccessful) {
                val body = response.body() ?: return@withContext Outcome.Unknown
                return@withContext Outcome.Received(body)
            }
            val code = response.code()
            val problem = response.errorBody()?.use {
                try {
                    wire.decodeFromString<Envelope>(it.string()).error.problem
                } catch (_: Exception) {
                    Problem.UNAVAILABLE
                }
            } ?: Problem.UNAVAILABLE
            when {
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
