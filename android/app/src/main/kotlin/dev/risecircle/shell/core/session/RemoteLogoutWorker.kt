package dev.risecircle.shell.core.session

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import java.util.concurrent.TimeUnit

internal enum class LogoutResult { CONFIRMED, RETRY, UNCONFIRMED, OBSOLETE }

@HiltWorker
class RemoteLogoutWorker @AssistedInject constructor(
    @Assisted context: Context,
    @Assisted parameters: WorkerParameters,
    private val sessions: SessionManager
) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result {
        val id = inputData.getString(ATTEMPT) ?: return Result.failure()
        return when (sessions.retryLogout(id)) {
            LogoutResult.CONFIRMED, LogoutResult.OBSOLETE -> Result.success()
            LogoutResult.UNCONFIRMED -> Result.failure()
            LogoutResult.RETRY -> Result.retry()
        }
    }

    companion object {
        private const val NAME = "remote_logout"
        private const val ATTEMPT = "attempt_id"

        internal fun schedule(context: Context, id: String?) {
            val manager = WorkManager.getInstance(context)
            if (id == null) {
                manager.cancelUniqueWork(NAME)
                return
            }
            val request = OneTimeWorkRequestBuilder<RemoteLogoutWorker>()
                .setInputData(workDataOf(ATTEMPT to id))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS)
                .build()
            manager.enqueueUniqueWork(NAME, ExistingWorkPolicy.REPLACE, request)
        }
    }
}
