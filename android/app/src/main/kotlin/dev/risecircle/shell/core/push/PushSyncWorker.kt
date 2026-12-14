package dev.risecircle.shell.core.push

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dev.risecircle.shell.core.network.Outcome
import java.util.concurrent.TimeUnit

@HiltWorker
class PushSyncWorker @AssistedInject constructor(
    @Assisted appContext: Context,
    @Assisted params: WorkerParameters,
    private val pushRepository: PushRepository
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val action = inputData.getString(KEY_ACTION) ?: ACTION_RECONCILE
        return when (action) {
            ACTION_BIND_TOKEN -> {
                val token = inputData.getString(KEY_TOKEN) ?: return Result.success()
                when (pushRepository.bindToken(token)) {
                    is Outcome.Unavailable -> Result.retry()
                    else -> Result.success()
                }
            }
            ACTION_RECONCILE -> {
                val eventId = inputData.getString(KEY_EVENT_ID)
                val category = inputData.getString(KEY_CATEGORY)
                if (pushRepository.reconcileFromHint(eventId, category)) {
                    Result.success()
                } else {
                    Result.retry()
                }
            }
            else -> Result.success()
        }
    }

    companion object {
        private const val KEY_ACTION = "action"
        private const val KEY_TOKEN = "token"
        private const val KEY_EVENT_ID = "event_id"
        private const val KEY_CATEGORY = "category"
        private const val ACTION_BIND_TOKEN = "bind_token"
        private const val ACTION_RECONCILE = "reconcile"

        fun enqueueTokenBind(context: Context, token: String) {
            val data = Data.Builder()
                .putString(KEY_ACTION, ACTION_BIND_TOKEN)
                .putString(KEY_TOKEN, token)
                .build()
            val req = OneTimeWorkRequestBuilder<PushSyncWorker>()
                .setInputData(data)
                .setConstraints(
                    Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
                )
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "push_token_bind",
                ExistingWorkPolicy.REPLACE,
                req
            )
        }

        fun enqueueReconcile(context: Context, eventId: String?, category: String?) {
            val data = Data.Builder()
                .putString(KEY_ACTION, ACTION_RECONCILE)
                .apply {
                    if (!eventId.isNullOrBlank()) putString(KEY_EVENT_ID, eventId)
                    if (!category.isNullOrBlank()) putString(KEY_CATEGORY, category)
                }
                .build()
            val req = OneTimeWorkRequestBuilder<PushSyncWorker>()
                .setInputData(data)
                .setConstraints(
                    Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
                )
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS)
                .build()
            val uniqueKey = if (!eventId.isNullOrBlank()) "push_sync_$eventId" else "push_sync_full"
            WorkManager.getInstance(context).enqueueUniqueWork(
                uniqueKey,
                ExistingWorkPolicy.KEEP,
                req
            )
        }
    }
}
