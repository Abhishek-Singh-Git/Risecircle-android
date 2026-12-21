package dev.risecircle.shell.feature.consent

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringSetPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import androidx.hilt.work.HiltWorker
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext

private val Context.pendingRevokeStore: DataStore<Preferences> by preferencesDataStore(
    name = "pending_consent_revocations"
)

@Singleton
class ConsentRepository @Inject constructor(
    @ApplicationContext private val context: Context,
    private val api: ConsentApi,
    private val sessions: SessionManager,
    private val dispatchers: AppDispatchers
) {
    private val keyPendingRevokes = stringSetPreferencesKey("contract_ids")

    suspend fun listContracts(): Outcome<ContractListResponseDto> =
        sessions.withAuthenticatedCall { token -> api.listContracts("Bearer $token") }

    suspend fun offerContract(
        circleId: String,
        request: ContractCreateRequestDto
    ): Outcome<ContractViewDto> = sessions.withAuthenticatedCall { token ->
        api.offerContract("Bearer $token", circleId, request)
    }

    suspend fun acceptContract(contractId: String, version: Long): Outcome<ContractViewDto> =
        sessions.withAuthenticatedCall { token ->
            api.acceptContract("Bearer $token", contractId, ContractDecisionRequestDto(version))
        }

    suspend fun declineContract(contractId: String, version: Long): Outcome<ContractViewDto> =
        sessions.withAuthenticatedCall { token ->
            api.declineContract("Bearer $token", contractId, ContractDecisionRequestDto(version))
        }

    suspend fun replaceContract(
        contractId: String,
        request: ContractReplaceRequestDto
    ): Outcome<ContractViewDto> = sessions.withAuthenticatedCall { token ->
        api.replaceContract("Bearer $token", contractId, request)
    }

    suspend fun revokeContract(contractId: String): Outcome<ContractViewDto> {
        // Persist revocation intent locally before remote call; never report success offline.
        withContext(dispatchers.io) {
            context.pendingRevokeStore.edit { prefs ->
                val current = prefs[keyPendingRevokes].orEmpty()
                prefs[keyPendingRevokes] = current + contractId
            }
        }
        val outcome = sessions.sendRevocation(api, contractId)
        if (outcome is Outcome.Received) {
            clearPendingRevocation(contractId)
        } else if (outcome is Outcome.Unavailable || outcome is Outcome.Unknown) {
            ConsentRevokeWorker.enqueuePriority(context)
        }
        return outcome
    }

    suspend fun pendingRevocations(): Set<String> = withContext(dispatchers.io) {
        context.pendingRevokeStore.data.first()[keyPendingRevokes].orEmpty()
    }

    suspend fun clearPendingRevocation(contractId: String) = withContext(dispatchers.io) {
        context.pendingRevokeStore.edit { prefs ->
            val current = prefs[keyPendingRevokes].orEmpty()
            prefs[keyPendingRevokes] = current - contractId
        }
    }

    suspend fun putHiddenApps(packages: List<String>): Outcome<HiddenAppsResponseDto> =
        sessions.withAuthenticatedCall { token ->
            api.putHiddenApps("Bearer $token", HiddenAppsPutRequestDto(packages))
        }
}

@HiltWorker
class ConsentRevokeWorker @AssistedInject constructor(
    @Assisted appContext: Context,
    @Assisted params: WorkerParameters,
    private val repository: ConsentRepository,
    private val api: ConsentApi,
    private val sessions: SessionManager
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        sessions.restoreSession()
        if (sessions.state.value !is SessionState.Authenticated) return Result.retry()
        val pending = repository.pendingRevocations()
        for (cid in pending) {
            val outcome = sessions.sendRevocation(api, cid)
            when (outcome) {
                is Outcome.Received -> repository.clearPendingRevocation(cid)
                is Outcome.Denied -> return Result.failure() // Keep the intent until revocation is confirmed.
                is Outcome.Unavailable, Outcome.Unknown -> return Result.retry()
            }
        }
        return Result.success()
    }

    companion object {
        fun enqueuePriority(context: Context) {
            val req = OneTimeWorkRequestBuilder<ConsentRevokeWorker>()
                .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
                .setConstraints(
                    Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
                )
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 10, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "consent_revoke_priority",
                ExistingWorkPolicy.REPLACE,
                req
            )
        }
    }
}

internal suspend fun SessionManager.sendRevocation(api: ConsentApi, contractId: String) =
    withAuthenticatedCall { token -> api.revokeContract("Bearer $token", contractId) }
