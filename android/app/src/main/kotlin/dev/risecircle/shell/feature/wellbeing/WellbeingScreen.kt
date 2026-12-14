package dev.risecircle.shell.feature.wellbeing

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.core.usage.UsageCoverage
import dev.risecircle.shell.core.usage.UsageSnapshot

@Composable
fun WellbeingScreen(
    state: WellbeingUiState,
    onOpenSettings: () -> Unit,
    onRefresh: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(modifier = modifier.padding(16.dp)) {
        Column(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                text = "Device-Private Usage Summary",
                style = MaterialTheme.typography.titleLarge
            )

            if (!state.hasUsageAccess) {
                Text(
                    text = "Purpose disclosure: RiseCircle computes your unlocked foreground " +
                        "screen time locally on this device only. Raw app events are never " +
                        "uploaded and are automatically purged on revocation or after 48 hours.",
                    style = MaterialTheme.typography.bodyMedium
                )
                Button(onClick = onOpenSettings) {
                    Text("Review Disclosure & Open Usage Access")
                }
            } else {
                val snap: UsageSnapshot? = state.snapshot
                val observedLabel = when {
                    snap == null -> "Unknown (not yet measured)"
                    snap.coverage == UsageCoverage.DENIED -> "Denied (Usage Access revoked)"
                    snap.coverage == UsageCoverage.UNKNOWN || snap.observedSeconds == null -> "Unknown"
                    else -> "${snap.observedSeconds / 60} min (${snap.observedSeconds} s)"
                }
                Text(
                    text = "Observed unlocked foreground: $observedLabel",
                    style = MaterialTheme.typography.bodyLarge
                )
                if (snap != null) {
                    Text(
                        text = "Coverage: ${snap.coverage.name}" +
                            if (snap.isStale) " (STALE >30m)" else "",
                        style = MaterialTheme.typography.bodySmall
                    )
                    Text(
                        text = "Last foreground event: ${snap.lastForegroundMs?.toString() ?: "Unknown"}",
                        style = MaterialTheme.typography.bodySmall
                    )
                    Text(
                        text = "Last keyguard-hidden proxy: ${snap.lastKeyguardHiddenMs?.toString() ?: "Unknown"}",
                        style = MaterialTheme.typography.bodySmall
                    )
                    Text(
                        text = "Last screen-interactive proxy: ${snap.lastScreenInteractiveMs?.toString() ?: "Unknown"}",
                        style = MaterialTheme.typography.bodySmall
                    )
                }
                Spacer(modifier = Modifier.height(4.dp))
                OutlinedButton(onClick = onRefresh, enabled = !state.loading) {
                    Text(if (state.loading) "Refreshing..." else "Refresh Usage Summary")
                }
            }
        }
    }
}
