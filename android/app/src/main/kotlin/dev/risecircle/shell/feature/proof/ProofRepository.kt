package dev.risecircle.shell.feature.proof

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.upload.ProofUploadClient
import dev.risecircle.shell.core.network.upload.UploadPutResult
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

@Singleton
class ProofRepository @Inject constructor(
    private val api: ProofApi,
    private val uploadClient: ProofUploadClient,
    private val sessions: SessionManager,
    private val threads: AppDispatchers
) {
    suspend fun createUploadIntent(
        attemptId: String,
        kind: String,
        bytes: Long,
        sha256: String
    ): Outcome<UploadIntentResponseDto> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token ->
            api.createUploadIntent(
                "Bearer $token",
                attemptId,
                UploadIntentRequestDto(kind, bytes, sha256)
            )
        }
    }

    suspend fun uploadToQuarantine(
        signedUrl: String,
        requiredHeaders: Map<String, String>,
        bytes: ByteArray
    ): UploadPutResult = withContext(threads.io) {
        uploadClient.putConditional(signedUrl, requiredHeaders, bytes)
    }

    suspend fun confirmUpload(intentId: String): Outcome<UploadConfirmResponseDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.confirmUpload("Bearer $token", intentId)
            }
        }

    suspend fun getUploadStatus(intentId: String): Outcome<UploadStatusResponseDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.getUploadStatus("Bearer $token", intentId)
            }
        }

    suspend fun submitProof(attemptId: String, assetId: String): Outcome<SubmitProofResponseDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.submitProof("Bearer $token", attemptId, SubmitProofRequestDto(assetId))
            }
        }

    suspend fun createViewGrant(attemptId: String): Outcome<ViewGrantResponseDto> =
        withContext(threads.io) {
            sessions.withAuthenticatedCall { token ->
                api.createViewGrant("Bearer $token", attemptId)
            }
        }

    suspend fun fetchOneTimeBytes(opaque: String): Outcome<ByteArray> = withContext(threads.io) {
        when (
            val res = sessions.withAuthenticatedCall { token ->
                api.fetchOneTimeStream("Bearer $token", "no-store", opaque)
            }
        ) {
            is Outcome.Ok -> Outcome.Ok(res.value.use { it.bytes() })
            is Outcome.Offline -> res
            is Outcome.Rejected -> res
            is Outcome.Denied -> res
            is Outcome.Unavailable -> res
            is Outcome.Unknown -> res
        }
    }

    suspend fun confirmView(grantId: String): Outcome<Unit> = withContext(threads.io) {
        sessions.withAuthenticatedCall { token ->
            api.confirmView("Bearer $token", grantId)
        }
    }
}
