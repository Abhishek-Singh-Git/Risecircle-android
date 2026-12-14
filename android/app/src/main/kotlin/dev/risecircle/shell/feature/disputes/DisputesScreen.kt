package dev.risecircle.shell.feature.disputes

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
fun DisputesScreen(
    state: DisputesUiState,
    attemptId: String,
    caseId: String?,
    onUpdateStatement: (String) -> Unit,
    onOpenAppeal: (String) -> Unit,
    onSubmitStatement: (String) -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(modifier = modifier.padding(24.dp)) {
        Column(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(text = "Appeal & Dispute", style = MaterialTheme.typography.titleLarge)
            Text(
                text = "Admins review only decision history, timestamps, and written statements. No proof media is retained.",
                style = MaterialTheme.typography.bodySmall
            )

            state.dispute?.let { d ->
                Text(
                    text = "Status: ${d.status} | Provisional: ${if (d.provisional) "Yes" else "No"}",
                    style = MaterialTheme.typography.titleMedium
                )
                d.resultingOutcome?.let {
                    Text(text = "Final outcome: $it", style = MaterialTheme.typography.bodyMedium)
                }
                d.decisionRationale?.let {
                    Text(text = "Rationale: $it", style = MaterialTheme.typography.bodySmall)
                }
                HorizontalDivider()
                d.statements.forEach { s ->
                    Text(text = "${s.role}: ${s.body}", style = MaterialTheme.typography.bodyMedium)
                }
            }

            OutlinedTextField(
                value = state.draftStatement,
                onValueChange = onUpdateStatement,
                label = { Text("Written statement (1-1000 chars)") },
                modifier = Modifier.fillMaxWidth()
            )
            Button(
                onClick = {
                    val activeCase = state.dispute?.caseId ?: caseId
                    if (activeCase != null) onSubmitStatement(activeCase) else onOpenAppeal(attemptId)
                },
                enabled = !state.loading,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
            ) {
                Text(if (state.dispute != null || caseId != null) "Submit Statement" else "Open Appeal")
            }

            state.error?.let {
                Text(text = it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            }

            OutlinedButton(
                onClick = onBack,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
            ) {
                Text("Back")
            }
        }
    }
}
