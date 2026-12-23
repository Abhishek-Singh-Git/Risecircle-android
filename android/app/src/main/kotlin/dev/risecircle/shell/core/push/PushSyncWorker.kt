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
import androidx.work.workDataOf
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlinx.coroutines.suspendCancellableCoroutine

@HiltWorker
class PushSyncWorker @AssistedInject constructor(
    @Assisted appContext: Context,
    @Assisted params: WorkerParameters,
    private val sessions: SessionManager,
    private val pushRepository: PushRepository
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        sessions.restoreSession()
        val action = inputData.getString(KEY_ACTION) ?: ACTION_RECONCILE
        return when (action) {
            ACTION_BIND_TOKEN -> {
                if (sessions.state.value !is SessionState.Authenticated) return Result.retry()
                if (FirebaseApp.getApps(applicationContext).none { it.name == FirebaseApp.DEFAULT_APP_NAME }) {
                    return Result.failure(workDataOf("reason" to "firebase_unconfigured"))
                }
                val token = currentToken() ?: return Result.retry()
                when (bindDisposition(pushRepository.bindToken(token))) {
                    BindDisposition.DONE -> Result.success()
                    BindDisposition.RETRY -> Result.retry()
                    BindDisposition.DENIED -> Result.failure()
                }
            }
            ACTION_RECONCILE -> {
                val category = inputData.getString(KEY_CATEGORY)
                val event = inputData.getString(KEY_EVENT)
                if (pushRepository.reconcileFromHint(eventId = event, category = category)) {
                    Result.success()
                } else {
                    Result.retry()
                }
            }
            else -> Result.success()
        }
    }

    private suspend fun currentToken(): String? {
        return suspendCancellableCoroutine { continuation ->
            FirebaseMessaging.getInstance().token.addOnCompleteListener { task ->
                continuation.resume(if (task.isSuccessful) task.result else null)
            }
        }
    }

    companion object {
        private const val KEY_ACTION = "action"
        private const val KEY_EVENT = "event_id"
        private const val KEY_CATEGORY = "category"
        private const val ACTION_BIND_TOKEN = "bind_token"
        private const val ACTION_RECONCILE = "reconcile"

        fun enqueueTokenBind(context: Context, token: String) {
            if (token.isNotBlank()) enqueueCurrentToken(context)
        }

        internal fun enqueueCurrentToken(context: Context) {
            // Resolve the current token at execution time. Never store FCM credentials in WorkData.
            val data = Data.Builder()
                .putString(KEY_ACTION, ACTION_BIND_TOKEN)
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
            if (eventId != null && inboxId(eventId) == null) return
            if (category != null && category !in alertCategories) return
            val data = Data.Builder()
                .putString(KEY_ACTION, ACTION_RECONCILE)
                .putString(KEY_EVENT, eventId)
                .apply {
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

internal enum class BindDisposition { DONE, RETRY, DENIED }

internal fun bindDisposition(outcome: Outcome<DeviceBindingResponse>): BindDisposition = when (outcome) {
    is Outcome.Received -> BindDisposition.DONE
    is Outcome.Unavailable, Outcome.Unknown -> BindDisposition.RETRY
    is Outcome.Denied -> BindDisposition.DENIED
}
