package dev.risecircle.shell.feature.support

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
import dev.risecircle.shell.core.restrictions.RestrictionState

@Composable
fun SupportJourneyScreen(
    state: SupportJourneyUiState,
    onDismissToday: () -> Unit,
    onOverrideNow: () -> Unit,
    onRevokeGrant: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(modifier = modifier.padding(16.dp)) {
        Column(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                text = "Accountable Support",
                style = MaterialTheme.typography.titleLarge
            )
            Text(
                text = "Stage: ${state.stageStatus.name}",
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.semantics {
                    contentDescription = "Support stage ${state.stageStatus.name}"
                }
            )
            Text(
                text = state.stageExplanation,
                style = MaterialTheme.typography.bodyMedium
            )
            Text(
                text = "Daily budget: ${state.dailyBudgetMinutes} min | " +
                    "Quiet hours: ${if (state.quietHoursActive) "Active" else "Off"}",
                style = MaterialTheme.typography.bodySmall
            )
            Text(
                text = "Helper available: ${if (state.helperAvailableToday) "Yes" else "No"} | " +
                    "Nudges remaining: ${state.remainingNudgeReceive}",
                style = MaterialTheme.typography.bodySmall
            )

            if (state.syntheticRestrictionTestMode && state.restrictionState is RestrictionState.Active) {
                Text(
                    text = "SYNTHETIC TEST RESTRICTION (no real app blocked)",
                    style = MaterialTheme.typography.labelLarge
                )
                Button(onClick = onOverrideNow) {
                    Text("Override Now (Offline-Safe)")
                }
            }

            state.statusBanner?.let { banner ->
                Text(text = banner, style = MaterialTheme.typography.bodySmall)
            }

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = onDismissToday) {
                    Text("Dismiss Today")
                }
                OutlinedButton(onClick = onRevokeGrant) {
                    Text("Withdraw Grant")
                }
                OutlinedButton(onClick = onBack) {
                    Text("Back")
                }
            }
        }
    }
}
