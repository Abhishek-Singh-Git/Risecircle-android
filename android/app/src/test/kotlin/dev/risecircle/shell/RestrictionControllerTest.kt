package dev.risecircle.shell

import dev.risecircle.shell.core.restrictions.FakeRestrictionAdapter
import dev.risecircle.shell.core.restrictions.RestrictionState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RestrictionControllerTest {

    @Test
    fun monotonicCountdownAndOverrideReleaseImmediately() {
        var mono = 10_000L
        var wall = 1_700_000_000_000L
        val adapter = FakeRestrictionAdapter(
            monotonicClockMs = { mono },
            wallClockMs = { wall }
        )

        val applied = adapter.apply(
            leaseId = "lease-1",
            appPackage = "com.example.video",
            durationSeconds = 300L,
            serverExpiresEpochMs = wall + 300_000L
        )
        assertTrue(applied)
        assertTrue(adapter.status() is RestrictionState.Active)

        // Advance monotonic clock by 100s -> still active
        mono += 100_000L
        wall += 100_000L
        assertTrue(adapter.status() is RestrictionState.Active)

        // Manual override releases immediately
        adapter.stop("manual_override")
        assertEquals(RestrictionState.Released("manual_override"), adapter.status())
    }

    @Test
    fun expiryAndUnknownAuthorityFailOpen() {
        var mono = 10_000L
        val wall = 1_700_000_000_000L
        val adapter = FakeRestrictionAdapter(
            monotonicClockMs = { mono },
            wallClockMs = { wall }
        )

        assertTrue(adapter.apply("lease-2", "com.example.video", 120L, wall + 120_000L))
        mono += 120_000L
        assertEquals(RestrictionState.Released("expired"), adapter.status())

        assertTrue(adapter.apply("lease-3", "com.example.video", 120L, wall + 120_000L))
        adapter.releaseOnUnknownAuthority()
        assertEquals(RestrictionState.Released("unknown_authority"), adapter.status())

        // Invalid duration rejected
        assertFalse(adapter.apply("lease-4", "com.example.video", 9999L, wall + 9999_000L))
    }
}
