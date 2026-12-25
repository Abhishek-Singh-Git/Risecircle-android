package dev.risecircle.shell

import dev.risecircle.shell.core.usage.RawUsageEvent
import dev.risecircle.shell.core.usage.UsageCoverage
import dev.risecircle.shell.core.usage.UsageEventType
import dev.risecircle.shell.core.usage.UsageIntervalReducer
import dev.risecircle.shell.core.usage.UsageSnapshot
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UsageReducerTest {

    @Test
    fun overlappingSplitScreenIntervalsCountOnceAndExcludeSystemUiAndSelf() {
        val dayStart = 1_700_000_000_000L
        val events = listOf(
            RawUsageEvent("android", UsageEventType.KEYGUARD_HIDDEN, dayStart + 1_000L),
            RawUsageEvent("android", UsageEventType.SCREEN_INTERACTIVE, dayStart + 1_500L),
            // App A: 10s..40s (30s)
            RawUsageEvent("com.example.study", UsageEventType.ACTIVITY_RESUMED, dayStart + 10_000L),
            // App B in split-screen: 20s..50s (overlaps 20s..40s, union = 10s..50s = 40s)
            RawUsageEvent("com.example.notes", UsageEventType.ACTIVITY_RESUMED, dayStart + 20_000L),
            RawUsageEvent("com.example.study", UsageEventType.ACTIVITY_PAUSED, dayStart + 40_000L),
            RawUsageEvent("com.example.notes", UsageEventType.ACTIVITY_STOPPED, dayStart + 50_000L),
            // Excluded apps must not count
            RawUsageEvent("com.android.systemui", UsageEventType.ACTIVITY_RESUMED, dayStart + 60_000L),
            RawUsageEvent("com.android.systemui", UsageEventType.ACTIVITY_PAUSED, dayStart + 90_000L),
            RawUsageEvent("dev.risecircle.shell", UsageEventType.ACTIVITY_RESUMED, dayStart + 100_000L),
            RawUsageEvent("dev.risecircle.shell", UsageEventType.ACTIVITY_PAUSED, dayStart + 130_000L)
        )

        val snap = UsageIntervalReducer.reduce(
            date = "2026-12-14",
            windowStartMs = dayStart,
            windowEndMs = dayStart + 200_000L,
            nowMs = dayStart + 200_000L,
            sourceGeneration = "gen-1",
            events = events
        )

        assertEquals(40L, snap.observedSeconds)
        assertEquals(UsageCoverage.COMPLETE, snap.coverage)
        assertEquals(dayStart + 20_000L, snap.lastForegroundMs)
        assertEquals("com.example.notes", snap.lastForegroundPackage)
        assertNull(snap.lastForegroundAppLabel)
        assertEquals(dayStart + 1_000L, snap.lastKeyguardHiddenMs)
        assertEquals(dayStart + 1_500L, snap.lastScreenInteractiveMs)
        assertFalse(snap.isStale)
    }

    @Test
    fun measuredZeroDistinguishedFromUnknownAndDenied() {
        val dayStart = 1_700_000_000_000L
        val zeroSnap = UsageIntervalReducer.reduce(
            date = "2026-12-14",
            windowStartMs = dayStart,
            windowEndMs = dayStart + 60_000L,
            nowMs = dayStart + 60_000L,
            sourceGeneration = "gen-1",
            events = emptyList()
        )
        assertEquals(0L, zeroSnap.observedSeconds)
        assertEquals(UsageCoverage.COMPLETE, zeroSnap.coverage)

        val unknown = UsageSnapshot.unknown("2026-12-14", dayStart + 60_000L, "gen-1")
        assertNull(unknown.observedSeconds)
        assertEquals(UsageCoverage.UNKNOWN, unknown.coverage)

        val denied = UsageSnapshot.denied("2026-12-14", dayStart + 60_000L, "gen-1")
        assertNull(denied.observedSeconds)
        assertEquals(UsageCoverage.DENIED, denied.coverage)
    }

    @Test
    fun shutdownGapMarksPartialAndMarksStaleAfterThirtyMinutes() {
        val dayStart = 1_700_000_000_000L
        val events = listOf(
            RawUsageEvent("com.example.video", UsageEventType.ACTIVITY_RESUMED, dayStart + 5_000L),
            RawUsageEvent("android", UsageEventType.DEVICE_SHUTDOWN, dayStart + 25_000L),
            RawUsageEvent("android", UsageEventType.DEVICE_STARTUP, dayStart + 100_000L)
        )
        val snap = UsageIntervalReducer.reduce(
            date = "2026-12-14",
            windowStartMs = dayStart,
            windowEndMs = dayStart + 120_000L,
            nowMs = dayStart + 120_000L + UsageSnapshot.STALE_THRESHOLD_MS + 1_000L,
            sourceGeneration = "gen-1",
            events = events
        )

        assertEquals(20L, snap.observedSeconds)
        assertEquals(UsageCoverage.PARTIAL, snap.coverage)
        assertTrue(snap.isStale)
    }

    @Test
    fun lastUsedAppIgnoresExcludedPackagesAndTracksPreWindowEvent() {
        val dayStart = 1_700_000_000_000L
        val events = listOf(
            RawUsageEvent("com.example.reader", UsageEventType.ACTIVITY_RESUMED, dayStart - 30_000L),
            RawUsageEvent("com.android.systemui", UsageEventType.ACTIVITY_RESUMED, dayStart + 5_000L),
            RawUsageEvent("com.google.android.apps.nexuslauncher", UsageEventType.ACTIVITY_RESUMED, dayStart + 10_000L),
            RawUsageEvent("dev.risecircle.shell", UsageEventType.ACTIVITY_RESUMED, dayStart + 15_000L)
        )
        val snap = UsageIntervalReducer.reduce(
            date = "2026-12-14",
            windowStartMs = dayStart,
            windowEndMs = dayStart + 60_000L,
            nowMs = dayStart + 60_000L,
            sourceGeneration = "gen-1",
            events = events
        )
        assertEquals(dayStart - 30_000L, snap.lastForegroundMs)
        assertEquals("com.example.reader", snap.lastForegroundPackage)
        assertNull(snap.lastForegroundAppLabel)
    }
}
