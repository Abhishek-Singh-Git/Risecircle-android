package dev.risecircle.shell

import dev.risecircle.shell.feature.recovery.BreathingPhase
import dev.risecircle.shell.feature.recovery.RecoveryController
import dev.risecircle.shell.feature.recovery.RecoverySource
import dev.risecircle.shell.feature.recovery.RecoveryState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RecoveryTest {

    @Test
    fun breathingFollowsFiveCyclesFourInSixOutAndSingleDailyAutoPrompt() {
        var mono = 1_000L
        var boot = 1L
        val controller = RecoveryController(
            monotonicClockMs = { mono },
            bootCountProvider = { boot }
        )

        // Excessive usage (65 min >= 60 min default) triggers 1 auto prompt per day
        val first = controller.maybeOfferAutomatic(
            source = RecoverySource.EXCESSIVE_USAGE,
            localDate = "2026-12-14",
            observedUsageMinutes = 65
        )
        assertNotNull(first)
        // Second auto prompt on same day suppressed
        val second = controller.maybeOfferAutomatic(
            source = RecoverySource.FAILED_GOAL,
            localDate = "2026-12-14"
        )
        assertNull(second)

        // Start breathing (reduced motion supported)
        controller.startBreathing(reducedMotion = true)
        val b0 = controller.state.value as RecoveryState.Breathing
        assertEquals(BreathingPhase.INHALE, b0.phase)
        assertEquals(4, b0.secondsRemainingInPhase)

        // Advance 4s -> exhale phase (6s)
        mono += 4_000L
        controller.tick()
        val b1 = controller.state.value as RecoveryState.Breathing
        assertEquals(BreathingPhase.EXHALE, b1.phase)
        assertEquals(6, b1.secondsRemainingInPhase)

        // Advance 46s more (total 50s = 5 cycles) -> completed
        mono += 46_000L
        controller.tick()
        assertEquals(RecoveryState.Completed("breathing"), controller.state.value)

        // Start 20-min focus, then simulate reboot -> prompts restart
        controller.startFocus()
        boot = 2L
        controller.tick()
        val focus = controller.state.value as RecoveryState.FocusTimer
        assertTrue(focus.paused)
        assertTrue(focus.rebootRestartPrompt)
    }
}
