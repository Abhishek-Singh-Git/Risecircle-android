package dev.risecircle.shell.feature.recovery

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.core.ui.CircleMark
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.LocalReduceMotion
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.RiseMotion
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle

@Composable
fun RecoveryScreen(
    state: RecoveryState,
    offer: RecoveryOffer?,
    onStartBreathing: () -> Unit,
    onStartFocus: () -> Unit,
    onPause: () -> Unit,
    onCancel: () -> Unit,
    onDismissOffer: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    warning: String? = null
) {
    JournalPage("Take a moment", "Private to this device. No score or sharing.", onBack, modifier) {
        if (warning != null) item("warning") { PageStatus(warning, true) }
        if (offer != null) item("offer") {
            PageStatus(offer.promptText)
            QuietAction("Not now", action = onDismissOffer)
        }
        when (state) {
            RecoveryState.Idle -> item("start") {
                Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
                    CircleMark()
                    SectionTitle("A little breathing room")
                    Text("Five gentle rounds. Breathe in for 4 seconds and out for 6. Stop whenever you like.")
                    PrimaryAction("Start breathing · 50 seconds", onStartBreathing)
                    QuietAction("Focus for 20 minutes", action = onStartFocus)
                }
            }
            is RecoveryState.Breathing -> item("breathing") {
                val inhale = state.phase == BreathingPhase.INHALE
                val paused = state.pausedElapsedMs != null
                val reduced = LocalReduceMotion.current || state.reducedMotion
                val scale by animateFloatAsState(if (reduced || inhale) 1f else .68f,
                    RiseMotion.settle(reduced), label = "Breathing circle")
                val ink = MaterialTheme.colorScheme.primary
                val fill = MaterialTheme.colorScheme.primaryContainer
                Canvas(Modifier.fillMaxWidth().height(128.dp)) {
                    val radius = this.size.minDimension * .44f * scale
                    drawCircle(fill, radius)
                    drawCircle(ink, radius, style = Stroke(3.dp.toPx()))
                }
                Text(when {
                    paused -> "Paused"
                    inhale -> "Breathe in"
                    else -> "Breathe out"
                }, Modifier.semantics { liveRegion = LiveRegionMode.Polite }, style = MaterialTheme.typography.headlineMedium)
                Text(state.secondsRemainingInPhase.toString() + " seconds · Round " + state.cycleIndex + " of 5")
                QuietAction(if (paused) "Resume breathing" else "Pause breathing", action = onPause)
                QuietAction("End breathing", action = onCancel)
            }
            is RecoveryState.FocusTimer -> item("focus") {
                if (state.rebootRestartPrompt) {
                    PageStatus("Your device restarted. Start a new focus session when you’re ready.")
                    PrimaryAction("Restart focus", onStartFocus)
                } else {
                    val seconds = (state.remainingMs + 999L) / 1000
                    SectionTitle(if (state.paused) "Focus paused" else "Time remaining")
                    Text((seconds / 60).toString() + " min " + seconds % 60 + " sec",
                        style = MaterialTheme.typography.headlineLarge)
                    QuietAction(if (state.paused) "Resume focus" else "Pause focus", action = onPause)
                }
                QuietAction("End focus", action = onCancel)
            }
            is RecoveryState.Completed -> item("done") {
                PageStatus("Session complete. Take your time.")
                PrimaryAction("Done", onCancel)
            }
        }
    }
}
