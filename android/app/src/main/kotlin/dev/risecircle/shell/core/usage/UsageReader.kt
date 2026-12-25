package dev.risecircle.shell.core.usage

import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.os.Build
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import java.time.LocalDate
import java.time.ZoneId
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

/**
 * Device-private usage reader. Never performs main-thread I/O and never uploads data externally.
 */
@Singleton
class UsageReader @Inject constructor(
    @ApplicationContext private val context: Context,
    private val accessChecker: UsageAccessChecker,
    private val store: PrivateUsageStore,
    private val dispatchers: AppDispatchers
) {
    suspend fun refreshToday(
        sourceGeneration: String,
        zoneId: ZoneId = ZoneId.systemDefault(),
        nowMs: Long = System.currentTimeMillis()
    ): UsageSnapshot = withContext(dispatchers.io) {
        val today = LocalDate.now(zoneId).toString()
        if (!accessChecker.hasUsageAccess()) {
            store.purgeAllOnRevocation(sourceGeneration)
            return@withContext UsageSnapshot.denied(today, nowMs, sourceGeneration)
        }
        val startOfDayMs = LocalDate.now(zoneId).atStartOfDay(zoneId).toInstant().toEpochMilli()
        val manager = context.getSystemService(Context.USAGE_STATS_SERVICE) as? UsageStatsManager
            ?: return@withContext UsageSnapshot.unknown(today, nowMs, sourceGeneration)

        val events = queryEvents(manager, startOfDayMs, nowMs)
        if (events == null) {
            return@withContext UsageSnapshot.unknown(today, nowMs, sourceGeneration)
        }
        val reduced = UsageIntervalReducer.reduce(
            date = today,
            windowStartMs = startOfDayMs,
            windowEndMs = nowMs,
            nowMs = nowMs,
            sourceGeneration = sourceGeneration,
            events = events
        )
        val snapshot = reduced.copy(lastForegroundAppLabel = resolveAppLabel(reduced.lastForegroundPackage))
        store.save(snapshot, nowMs)
        snapshot
    }

    private fun resolveAppLabel(packageName: String?): String? {
        val pkg = packageName ?: return null
        return runCatching {
            val info = context.packageManager.getApplicationInfo(pkg, 0)
            context.packageManager.getApplicationLabel(info).toString().takeIf { it.isNotBlank() }
        }.getOrNull() ?: pkg
    }

    suspend fun readCached(
        sourceGeneration: String,
        zoneId: ZoneId = ZoneId.systemDefault(),
        nowMs: Long = System.currentTimeMillis()
    ): UsageSnapshot = withContext(dispatchers.io) {
        val today = LocalDate.now(zoneId).toString()
        if (!accessChecker.hasUsageAccess()) {
            store.purgeAllOnRevocation(sourceGeneration)
            return@withContext UsageSnapshot.denied(today, nowMs, sourceGeneration)
        }
        store.load(sourceGeneration, today, nowMs)
            ?: UsageSnapshot.unknown(today, nowMs, sourceGeneration)
    }

    suspend fun purgeOnRevocation(sourceGeneration: String?) {
        store.purgeAllOnRevocation(sourceGeneration)
    }

    private fun queryEvents(
        manager: UsageStatsManager,
        startMs: Long,
        endMs: Long
    ): List<RawUsageEvent>? {
        if (endMs <= startMs) return emptyList()
        val raw = runCatching { manager.queryEvents(startMs, endMs) }.getOrNull() ?: return null
        val out = mutableListOf<RawUsageEvent>()
        val event = UsageEvents.Event()
        while (raw.hasNextEvent()) {
            raw.getNextEvent(event)
            val mapped = mapEventType(event.eventType) ?: continue
            val pkg = event.packageName ?: continue
            out.add(RawUsageEvent(packageName = pkg, eventType = mapped, timestampMs = event.timeStamp))
        }
        return out
    }

    @Suppress("DEPRECATION")
    private fun mapEventType(androidType: Int): UsageEventType? = when (androidType) {
        UsageEvents.Event.ACTIVITY_RESUMED -> UsageEventType.ACTIVITY_RESUMED
        UsageEvents.Event.ACTIVITY_PAUSED -> UsageEventType.ACTIVITY_PAUSED
        UsageEvents.Event.ACTIVITY_STOPPED -> UsageEventType.ACTIVITY_STOPPED
        UsageEvents.Event.KEYGUARD_HIDDEN -> UsageEventType.KEYGUARD_HIDDEN
        UsageEvents.Event.KEYGUARD_SHOWN -> UsageEventType.KEYGUARD_SHOWN
        UsageEvents.Event.SCREEN_INTERACTIVE -> UsageEventType.SCREEN_INTERACTIVE
        UsageEvents.Event.SCREEN_NON_INTERACTIVE -> UsageEventType.SCREEN_NON_INTERACTIVE
        UsageEvents.Event.DEVICE_SHUTDOWN -> UsageEventType.DEVICE_SHUTDOWN
        UsageEvents.Event.DEVICE_STARTUP -> UsageEventType.DEVICE_STARTUP
        else -> {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q && androidType == UsageEvents.Event.MOVE_TO_FOREGROUND) {
                UsageEventType.ACTIVITY_RESUMED
            } else if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q && androidType == UsageEvents.Event.MOVE_TO_BACKGROUND) {
                UsageEventType.ACTIVITY_PAUSED
            } else {
                null
            }
        }
    }
}
