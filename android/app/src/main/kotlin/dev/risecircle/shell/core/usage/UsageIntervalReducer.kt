package dev.risecircle.shell.core.usage

/**
 * Pure, deterministic reducer for Android UsageEvents.
 *
 * Implements D10 rules:
 * - Counts the union of observed unlocked foreground intervals for user-facing apps
 *   (multi-window/split-screen overlaps count once).
 * - Excludes System UI, launchers, lock screen, and this app itself.
 * - Never interpolates across unknown gaps, shutdowns, or clock jumps.
 * - Tracks lastForegroundMs, lastKeyguardHiddenMs, and lastScreenInteractiveMs separately.
 */
object UsageIntervalReducer {

    private val defaultExcludedPackages = setOf(
        "dev.risecircle.shell",
        "com.android.systemui",
        "com.google.android.apps.nexuslauncher",
        "com.android.launcher",
        "com.android.launcher2",
        "com.android.launcher3",
        "com.sec.android.app.launcher",
        "com.miui.home",
        "com.oneplus.launcher",
        "com.oppo.launcher",
        "com.android.keyguard"
    )

    fun reduce(
        date: String,
        windowStartMs: Long,
        windowEndMs: Long,
        nowMs: Long,
        sourceGeneration: String,
        events: List<RawUsageEvent>,
        extraExcludedPackages: Set<String> = emptySet(),
        initiallyUnlocked: Boolean = true
    ): UsageSnapshot {
        if (windowEndMs <= windowStartMs) {
            return UsageSnapshot.unknown(date, nowMs, sourceGeneration)
        }
        val excluded = defaultExcludedPackages + extraExcludedPackages
        val sorted = events.sortedBy { it.timestampMs }

        var unlocked = initiallyUnlocked
        var hasGapOrAnomaly = false
        var lastForegroundMs: Long? = null
        var lastForegroundPackage: String? = null
        var lastKeyguardHiddenMs: Long? = null
        var lastScreenInteractiveMs: Long? = null

        val activeStarts = mutableMapOf<String, Long>()
        val rawIntervals = mutableListOf<Pair<Long, Long>>()
        var prevTs = windowStartMs

        fun closeAllActive(atMs: Long) {
            val clampedEnd = atMs.coerceIn(windowStartMs, windowEndMs)
            activeStarts.forEach { (_, start) ->
                if (clampedEnd > start) {
                    rawIntervals.add(start to clampedEnd)
                }
            }
            activeStarts.clear()
        }

        for (ev in sorted) {
            if (ev.timestampMs < windowStartMs) {
                when (ev.eventType) {
                    UsageEventType.KEYGUARD_HIDDEN -> {
                        unlocked = true
                        lastKeyguardHiddenMs = ev.timestampMs
                    }
                    UsageEventType.KEYGUARD_SHOWN -> unlocked = false
                    UsageEventType.SCREEN_INTERACTIVE -> lastScreenInteractiveMs = ev.timestampMs
                    UsageEventType.ACTIVITY_RESUMED -> {
                        if (ev.packageName !in excluded) {
                            lastForegroundMs = ev.timestampMs
                            lastForegroundPackage = ev.packageName
                        }
                    }
                    else -> Unit
                }
                continue
            }
            if (ev.timestampMs > windowEndMs) {
                continue
            }
            if (ev.timestampMs < prevTs) {
                hasGapOrAnomaly = true
            }
            prevTs = ev.timestampMs

            when (ev.eventType) {
                UsageEventType.KEYGUARD_HIDDEN -> {
                    lastKeyguardHiddenMs = ev.timestampMs
                    unlocked = true
                }
                UsageEventType.KEYGUARD_SHOWN -> {
                    closeAllActive(ev.timestampMs)
                    unlocked = false
                }
                UsageEventType.SCREEN_INTERACTIVE -> {
                    lastScreenInteractiveMs = ev.timestampMs
                }
                UsageEventType.SCREEN_NON_INTERACTIVE -> {
                    closeAllActive(ev.timestampMs)
                }
                UsageEventType.DEVICE_SHUTDOWN -> {
                    closeAllActive(ev.timestampMs)
                    hasGapOrAnomaly = true
                }
                UsageEventType.DEVICE_STARTUP -> {
                    activeStarts.clear()
                    hasGapOrAnomaly = true
                }
                UsageEventType.ACTIVITY_RESUMED -> {
                    if (ev.packageName !in excluded) {
                        lastForegroundMs = ev.timestampMs
                        lastForegroundPackage = ev.packageName
                        if (unlocked && !activeStarts.containsKey(ev.packageName)) {
                            activeStarts[ev.packageName] = ev.timestampMs.coerceAtLeast(windowStartMs)
                        }
                    }
                }
                UsageEventType.ACTIVITY_PAUSED, UsageEventType.ACTIVITY_STOPPED -> {
                    val start = activeStarts.remove(ev.packageName)
                    if (start != null && ev.timestampMs > start) {
                        rawIntervals.add(start to ev.timestampMs)
                    }
                }
            }
        }

        // Close any still-open intervals at windowEndMs without interpolating past windowEndMs.
        if (unlocked && activeStarts.isNotEmpty()) {
            closeAllActive(windowEndMs)
        }

        val merged = mergeIntervals(rawIntervals)
        val totalMs = merged.sumOf { (s, e) -> (e - s).coerceAtLeast(0L) }
        val asOf = listOfNotNull(lastForegroundMs, lastKeyguardHiddenMs, lastScreenInteractiveMs, windowEndMs).maxOrNull()
            ?: windowEndMs
        val clampedAsOf = asOf.coerceAtMost(nowMs)
        val isStale = (nowMs - clampedAsOf) > UsageSnapshot.STALE_THRESHOLD_MS
        val coverage = if (hasGapOrAnomaly) UsageCoverage.PARTIAL else UsageCoverage.COMPLETE

        return UsageSnapshot(
            date = date,
            observedSeconds = totalMs / 1000L,
            coverage = coverage,
            asOfMs = clampedAsOf,
            sourceGeneration = sourceGeneration,
            lastForegroundMs = lastForegroundMs,
            lastForegroundPackage = lastForegroundPackage,
            lastKeyguardHiddenMs = lastKeyguardHiddenMs,
            lastScreenInteractiveMs = lastScreenInteractiveMs,
            isStale = isStale
        )
    }

    /** Merges overlapping intervals so multi-window/split-screen usage is counted only once. */
    fun mergeIntervals(intervals: List<Pair<Long, Long>>): List<Pair<Long, Long>> {
        if (intervals.isEmpty()) return emptyList()
        val sorted = intervals.filter { it.second > it.first }.sortedBy { it.first }
        if (sorted.isEmpty()) return emptyList()
        val out = mutableListOf<Pair<Long, Long>>()
        var curStart = sorted[0].first
        var curEnd = sorted[0].second
        for (i in 1 until sorted.size) {
            val (s, e) = sorted[i]
            if (s <= curEnd) {
                if (e > curEnd) curEnd = e
            } else {
                out.add(curStart to curEnd)
                curStart = s
                curEnd = e
            }
        }
        out.add(curStart to curEnd)
        return out
    }
}
