package dev.risecircle.shell

import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.Problem
import dev.risecircle.shell.core.ui.*
import org.junit.Assert.*
import org.junit.Test

class ShellPolicyTest {
    @Test fun statusKeepsUnknownWritesSeparateFromOfflineReads() {
        fun status(result: Outcome<List<String>>?) = displayState(result) { it.isEmpty() }
        assertEquals(DisplayState.Loading, status(null))
        assertEquals(DisplayState.Content, status(Outcome.Received(listOf("entry"))))
        assertEquals(DisplayState.Empty, status(Outcome.Received(emptyList())))
        assertEquals(DisplayState.Denied, status(Outcome.Denied(403, Problem.FORBIDDEN)))
        assertEquals(DisplayState.Unavailable, status(Outcome.Unavailable()))
        assertEquals(DisplayState.Unconfirmed, status(Outcome.Unknown))
    }

    @Test fun shortSwipeNeverConfirmsAndStaggerIsBounded() {
        assertFalse(RiseMotion.confirmSwipe(.849f))
        assertFalse(RiseMotion.confirmSwipe(Float.NaN))
        assertTrue(RiseMotion.confirmSwipe(.85f))
        assertTrue(RiseMotion.confirmSwipe(1f))
        assertEquals(0, RiseMotion.revealDelay(-1))
        assertTrue(RiseMotion.revealDelay(Int.MAX_VALUE) + RiseMotion.FadeMs <= 500)
    }
}
