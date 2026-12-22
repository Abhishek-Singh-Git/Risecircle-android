package dev.risecircle.shell.core.usage

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.time.ZoneId
import java.util.concurrent.TimeUnit

/**
 * Best-effort 15-minute periodic usage reducer.
 * Rechecks Usage Access on every execution; stops periodic scheduling and purges local summaries on revocation.
 */
@HiltWorker
class UsageRefreshWorker @AssistedInject constructor(
    @Assisted appContext: Context,
    @Assisted params: WorkerParameters,
    private val accessChecker: UsageAccessChecker,
    private val usageReader: UsageReader,
    private val sessionManager: SessionManager
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val active = sessionManager.state.value as? SessionState.Authenticated
        if (!accessChecker.hasUsageAccess()) {
            usageReader.purgeOnRevocation(active?.sessionId)
            cancel(applicationContext)
            return Result.success()
        }
        // A scheduler wake-up alone does not authorize reading device activity.
        if (active == null) return Result.success()
        usageReader.refreshToday(sourceGeneration = active.sessionId, zoneId = ZoneId.of(active.profile.zone))
        return Result.success()
    }

    companion object {
        private const val UNIQUE_WORK_NAME = "private_usage_refresh_15m"

        fun schedule(context: Context) {
            val request = PeriodicWorkRequestBuilder<UsageRefreshWorker>(15, TimeUnit.MINUTES)
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                UNIQUE_WORK_NAME,
                ExistingPeriodicWorkPolicy.KEEP,
                request
            )
        }

        fun cancel(context: Context) {
            WorkManager.getInstance(context).cancelUniqueWork(UNIQUE_WORK_NAME)
        }
    }
}
