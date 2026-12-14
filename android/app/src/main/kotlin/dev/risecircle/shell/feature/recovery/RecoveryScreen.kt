package dev.risecircle.shell.feature.recovery

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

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
    modifier: Modifier = Modifier
) {
    Surface(modifier = modifier.padding(16.dp)) {
        Column(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                text = "Voluntary Recovery & Focus",
                style = MaterialTheme.typography.titleLarge
            )

            if (offer != null) {
                Text(text = offer.promptText, style = MaterialTheme.typography.bodyMedium)
                OutlinedButton(onClick = onDismissOffer) {
                    Text("Not now")
                }
            }

            when (state) {
                is RecoveryState.Idle -> {
                    Button(onClick = onStartBreathing) {
                        Text("Start 5-Cycle Breathing (4s in / 6s out)")
                    }
                    Button(onClick = onStartFocus) {
                        Text("Start 20-Minute Focus")
                    }
                }
                is RecoveryState.Breathing -> {
                    val phaseLabel = if (state.phase == BreathingPhase.INHALE) "Inhale" else "Exhale"
                    Text(
                        text = "$phaseLabel (${state.secondsRemainingInPhase}s) · Cycle ${state.cycleIndex}/5",
                        style = MaterialTheme.typography.headlineSmall,
                        modifier = Modifier.semantics {
                            contentDescription = "$phaseLabel ${state.secondsRemainingInPhase} seconds, cycle ${state.cycleIndex} of 5"
                        }
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = onPause) { Text("Pause") }
                        OutlinedButton(onClick = onCancel) { Text("Exit") }
                    }
                }
                is RecoveryState.FocusTimer -> {
                    val mins = state.remainingMs / 60_000L
                    val secs = (state.remainingMs % 60_000L) / 1000L
                    if (state.rebootRestartPrompt) {
                        Text("Device restarted. Would you like to restart your focus timer?")
                    }
                    Text(
                        text = "Focus remaining: ${mins}m ${secs}s",
                        style = MaterialTheme.typography.headlineSmall
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = onPause) { Text("Pause") }
                        OutlinedButton(onClick = onCancel) { Text("Cancel") }
                    }
                }
                is RecoveryState.Completed -> {
                    Text("Session complete. No score, no pressure.")
                    Button(onClick = onCancel) { Text("Done") }
                }
            }

            OutlinedButton(onClick = onBack) {
                Text("Back")
            }
        }
    }
}
