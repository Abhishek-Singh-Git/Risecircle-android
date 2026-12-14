package dev.risecircle.shell.feature.challenges.history

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.feature.challenges.AttemptViewDto

fun displayPartyName(rawName: String?): String =
    if (rawName.isNullOrBlank()) "[Deleted User]" else rawName

@Composable
fun ChallengeHistoryScreen(
    items: List<AttemptViewDto>,
    partyNames: Map<String, String?>,
    onOpenAppeal: (attemptId: String) -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(modifier = modifier.padding(24.dp)) {
        LazyColumn(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            item(key = "header") {
                Text(text = "Challenge History", style = MaterialTheme.typography.titleLarge)
            }
            items(items, key = { it.attemptId }) { attempt ->
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(text = attempt.conditions, style = MaterialTheme.typography.bodyLarge)
                    Text(
                        text = "Participant: ${displayPartyName(partyNames[attempt.participantId])} | Status: ${attempt.state}",
                        style = MaterialTheme.typography.bodySmall
                    )
                    OutlinedButton(
                        onClick = { onOpenAppeal(attempt.attemptId) },
                        modifier = Modifier.heightIn(min = 48.dp)
                    ) {
                        Text("Open Appeal / View Status")
                    }
                    HorizontalDivider()
                }
            }
            item(key = "back") {
                OutlinedButton(
                    onClick = onBack,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                ) {
                    Text("Back")
                }
            }
        }
    }
}
