package dev.risecircle.shell.feature.rituals

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

@Composable
fun RitualsScreen(
    state: RitualsUiState,
    onRefresh: () -> Unit,
    onDecide: (String, String) -> Unit,
    onCancel: (String) -> Unit,
    onCheckIn: (String) -> Unit,
    onBack: () -> Unit
) {
    Scaffold(containerColor = MaterialTheme.colorScheme.background) { padding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 24.dp),
            contentPadding = PaddingValues(vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            item(key = "header") {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "Shared rituals",
                        style = MaterialTheme.typography.headlineMedium,
                        modifier = Modifier.semantics { heading() }
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        TextButton(onClick = onRefresh) { Text("Refresh") }
                        TextButton(onClick = onBack) { Text("Back") }
                    }
                }
            }

            if (state.delayedSync) {
                item(key = "delayed_sync") {
                    Text(
                        text = "Sync delayed — check-in requires server window confirmation.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.error
                    )
                }
            }

            if (state.error != null) {
                item(key = "error") {
                    Text(
                        text = state.error,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.error
                    )
                }
            }

            if (state.rituals.isEmpty()) {
                item(key = "empty") {
                    Text(
                        text = if (state.loading) "Loading rituals..." else "No shared rituals yet.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            } else {
                items(state.rituals, key = { it.ritualId }) { ritual ->
                    Surface(
                        color = MaterialTheme.colorScheme.surface,
                        shape = MaterialTheme.shapes.medium
                    ) {
                        Column(Modifier.fillMaxWidth().padding(16.dp)) {
                            Text(ritual.title, style = MaterialTheme.typography.titleMedium)
                            Text(
                                "${ritual.durationMinutes} min • ${ritual.recurrence} • ${ritual.status}",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                            Text(
                                "Participants: ${ritual.members.count { it.status == "accepted" }} accepted / ${ritual.members.size} total",
                                style = MaterialTheme.typography.bodySmall
                            )
                            Spacer(Modifier.height(8.dp))
                            ritual.occurrences.firstOrNull { it.status == "scheduled" }?.let { occ ->
                                Text(
                                    formatRitualWindow(occ.startsAt, ritual.organizerZone),
                                    style = MaterialTheme.typography.bodySmall
                                )
                                Text(
                                    "Checked in: ${occ.checkedInCount} • ${if (occ.myCheckedIn) "You checked in" else "Not checked in"}",
                                    style = MaterialTheme.typography.labelSmall
                                )
                                Spacer(Modifier.height(8.dp))
                                if (!occ.myCheckedIn && ritual.status == "active") {
                                    Button(onClick = { onCheckIn(occ.occurrenceId) }) {
                                        Text("Self check-in")
                                    }
                                }
                            }
                            if (ritual.status == "active") {
                                Spacer(Modifier.height(8.dp))
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedButton(onClick = { onDecide(ritual.ritualId, "accept") }) {
                                        Text("Accept")
                                    }
                                    OutlinedButton(onClick = { onDecide(ritual.ritualId, "withdraw") }) {
                                        Text("Withdraw")
                                    }
                                    TextButton(onClick = { onCancel(ritual.ritualId) }) {
                                        Text("Cancel series")
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
