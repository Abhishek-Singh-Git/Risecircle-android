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
        sessions.withAuthenticatedCall { bearer -> api.listContracts(bearer) }

    suspend fun offerContract(
        circleId: String,
        request: ContractCreateRequestDto
    ): Outcome<ContractViewDto> = sessions.withAuthenticatedCall { bearer ->
        api.offerContract(bearer, circleId, request)
    }

    suspend fun acceptContract(contractId: String, version: Long): Outcome<ContractViewDto> =
        sessions.withAuthenticatedCall { bearer ->
            api.acceptContract(bearer, contractId, ContractDecisionRequestDto(version))
        }

    suspend fun declineContract(contractId: String, version: Long): Outcome<ContractViewDto> =
        sessions.withAuthenticatedCall { bearer ->
            api.declineContract(bearer, contractId, ContractDecisionRequestDto(version))
        }

    suspend fun replaceContract(
        contractId: String,
        request: ContractReplaceRequestDto
    ): Outcome<ContractViewDto> = sessions.withAuthenticatedCall { bearer ->
        api.replaceContract(bearer, contractId, request)
    }

    suspend fun revokeContract(contractId: String): Outcome<ContractViewDto> {
        // Persist revocation intent locally before remote call; never report success offline.
        withContext(dispatchers.io) {
            context.pendingRevokeStore.edit { prefs ->
                val current = prefs[keyPendingRevokes].orEmpty()
                prefs[keyPendingRevokes] = current + contractId
            }
        }
        val outcome = sessions.withAuthenticatedCall { bearer ->
            api.revokeContract(bearer, contractId)
        }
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
        sessions.withAuthenticatedCall { bearer ->
            api.putHiddenApps(bearer, HiddenAppsPutRequestDto(packages))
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
        val pending = repository.pendingRevocations()
        for (cid in pending) {
            val outcome = sessions.withAuthenticatedCall { bearer ->
                api.revokeContract(bearer, cid)
            }
            when (outcome) {
                is Outcome.Received -> repository.clearPendingRevocation(cid)
                is Outcome.Denied -> repository.clearPendingRevocation(cid)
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
