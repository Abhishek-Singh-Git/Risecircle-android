package dev.risecircle.shell.feature.consent

import android.content.Context
import android.os.Build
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
import dev.risecircle.shell.core.storage.PrivateRecords
import java.io.IOException
import java.security.MessageDigest
import java.util.Base64
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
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
    private val legacy = stringSetPreferencesKey("contract_ids")
    private val unassigned = stringSetPreferencesKey("sealed_legacy")
    private fun queue(owner: String) = stringSetPreferencesKey("withdraw_" + owner)
    private fun currentOwner() = (sessions.state.value as? SessionState.Authenticated)?.withdrawalOwner()

    internal fun actorId() = (sessions.state.value as? SessionState.Authenticated)?.profile?.id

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
        val owner = currentOwner() ?: return Outcome.Unknown
        var confirmed = false
        try {
            withContext(NonCancellable + dispatchers.io) {
                context.pendingRevokeStore.edit { prefs ->
                    val rows = prefs[queue(owner)].orEmpty()
                    if (rows.none { PrivateRecords.read(owner, it) == contractId }) {
                        prefs[queue(owner)] = rows + PrivateRecords.seal(owner, contractId)
                    }
                }
            }
            val result = sessions.sendOwnedWithdrawal(api, contractId, owner)
            confirmed = result.confirmedWithdrawal(contractId)
            if (confirmed) clear(owner, contractId)
            return if (!confirmed && result is Outcome.Received) Outcome.Unknown else result
        } finally {
            if (!confirmed) withContext(NonCancellable + dispatchers.io) {
                ConsentRevokeWorker.enqueuePriority(context)
            }
        }
    }

    // Previous releases did not record the account. Adopt only IDs returned for the signed-in party.
    internal suspend fun reconcile(contracts: List<ContractViewDto>, actor: String) {
        val auth = sessions.state.value as? SessionState.Authenticated ?: return
        if (actor != auth.profile.id) return
        val owner = auth.withdrawalOwner()
        withContext(dispatchers.io) {
            context.pendingRevokeStore.edit { prefs ->
                if (currentOwner() != owner) return@edit
                val mine = contracts.filter { it.helperId == actor || it.doerId == actor }
                val old = prefs[legacy].orEmpty() + prefs[unassigned].orEmpty().map {
                    PrivateRecords.read("withdraw-legacy", it)
                }
                val matching = old.intersect(mine.map { it.id }.toSet())
                val done = mine.filter { it.state == "revoked" }.map { it.id }.toSet()
                val rows = prefs[queue(owner)].orEmpty()
                val ids = rows.map { PrivateRecords.read(owner, it) }.toSet()
                if (matching.isNotEmpty() || ids.any { it in done }) {
                    prefs[queue(owner)] = ((ids + matching) - done).map { PrivateRecords.seal(owner, it) }.toSet()
                }
                if (old.isNotEmpty()) {
                    prefs.remove(legacy)
                    prefs[unassigned] = (old - matching).map { PrivateRecords.seal("withdraw-legacy", it) }.toSet()
                }
                if (matching.isNotEmpty() && (matching - done).isNotEmpty()) {
                    ConsentRevokeWorker.enqueuePriority(context)
                }
            }
        }
    }

    internal fun withdrawalChanges() = context.pendingRevokeStore.data.map { Unit }.flowOn(dispatchers.io)

    suspend fun pendingRevocations(): Set<String> {
        val owner = currentOwner() ?: return emptySet()
        return pending(owner)
    }

    internal suspend fun pending(owner: String): Set<String> = withContext(dispatchers.io) {
        context.pendingRevokeStore.data.first()[queue(owner)].orEmpty()
            .map { PrivateRecords.read(owner, it) }.toSet()
    }

    suspend fun clearPendingRevocation(contractId: String) = clear(checkNotNull(currentOwner()), contractId)

    internal suspend fun clear(owner: String, contractId: String) = withContext(dispatchers.io) {
        context.pendingRevokeStore.edit { prefs ->
            prefs[queue(owner)] = prefs[queue(owner)].orEmpty()
                .filterNot { PrivateRecords.read(owner, it) == contractId }.toSet()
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

    override suspend fun doWork(): Result = try {
        sessions.restoreSession()
        val owner = (sessions.state.value as? SessionState.Authenticated)?.withdrawalOwner()
        if (owner == null) Result.retry() else {
            when (drainWithdrawals(repository.pending(owner),
                send = { sessions.sendOwnedWithdrawal(api, it, owner) },
                clear = { repository.clear(owner, it) })) {
                WithdrawalResult.COMPLETE -> Result.success()
                WithdrawalResult.RETRY -> Result.retry()
                WithdrawalResult.REVIEW -> Result.failure()
            }
        }
    } catch (cancelled: CancellationException) {
        throw cancelled
    } catch (_: Exception) {
        Result.retry()
    }

    companion object {
        fun enqueuePriority(context: Context) {
            val req = OneTimeWorkRequestBuilder<ConsentRevokeWorker>()
                .apply {
                    if (Build.VERSION.SDK_INT >= 31) setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
                }
                .setConstraints(
                    Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
                )
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 10, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "consent_revoke_priority",
                ExistingWorkPolicy.APPEND_OR_REPLACE,
                req
            )
        }
    }
}

internal fun SessionState.Authenticated.withdrawalOwner(): String =
    "withdraw-" + Base64.getUrlEncoder().withoutPadding().encodeToString(
        MessageDigest.getInstance("SHA-256").digest(profile.id.encodeToByteArray())
    )

internal fun Outcome<ContractViewDto>.confirmedWithdrawal(id: String) =
    this is Outcome.Received && value.id == id && value.state == "revoked"

internal suspend fun SessionManager.sendRevocation(api: ConsentApi, contractId: String): Outcome<ContractViewDto> {
    val auth = state.value as? SessionState.Authenticated ?: return Outcome.Unknown
    return sendOwnedWithdrawal(api, contractId, auth.withdrawalOwner())
}

internal suspend fun SessionManager.sendOwnedWithdrawal(api: ConsentApi, contractId: String, owner: String) =
    withAuthenticatedCall { token ->
        if ((state.value as? SessionState.Authenticated)?.withdrawalOwner() != owner) {
            throw IOException("Session changed")
        }
        api.revokeContract("Bearer $token", contractId)
    }

internal enum class WithdrawalResult { COMPLETE, RETRY, REVIEW }

internal suspend fun drainWithdrawals(
    ids: Set<String>, send: suspend (String) -> Outcome<ContractViewDto>, clear: suspend (String) -> Unit
): WithdrawalResult {
    var status = WithdrawalResult.COMPLETE
    for (id in ids) {
        val response = send(id)
        when {
            response.confirmedWithdrawal(id) -> clear(id)
            response is Outcome.Denied && response.status != 401 -> {
                if (status == WithdrawalResult.COMPLETE) status = WithdrawalResult.REVIEW
            }
            else -> status = WithdrawalResult.RETRY
        }
    }
    return status
}
