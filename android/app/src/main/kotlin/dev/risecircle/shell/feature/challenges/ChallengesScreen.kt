package dev.risecircle.shell.feature.challenges

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

@Composable
fun ChallengesScreen(
    state: ChallengesUiState,
    circleId: String,
    availableMembers: List<Pair<String, String>>,
    availableGoals: List<Pair<String, String>>,
    remainingSecondsProvider: (String) -> Long,
    onUpdateDraft: (conditions: String?, stakes: String?, hoursAhead: Int?, mode: String?) -> Unit,
    onToggleParticipant: (String) -> Unit,
    onSelectGoal: (String?) -> Unit,
    onCreateChallenge: (String) -> Unit,
    onDecideAttempt: (attemptId: String, choice: String, deadline: String) -> Unit,
    onReportParty: (String) -> Unit,
    onBlockParty: (String) -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(modifier = modifier.padding(24.dp)) {
        LazyColumn(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            item(key = "header") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(text = "Challenges", style = MaterialTheme.typography.titleLarge)
                    Text(
                        text = "Invite friends or a partner. Progress stays private unless shared.",
                        style = MaterialTheme.typography.bodyMedium
                    )
                }
            }

            item(key = "creator_form") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(text = "Create Challenge", style = MaterialTheme.typography.titleMedium)
                    OutlinedTextField(
                        value = state.draftConditions,
                        onValueChange = { onUpdateDraft(it, null, null, null) },
                        label = { Text("Conditions") },
                        modifier = Modifier.fillMaxWidth()
                    )
                    OutlinedTextField(
                        value = state.draftStakes,
                        onValueChange = { onUpdateDraft(null, it, null, null) },
                        label = { Text("Optional stakes") },
                        modifier = Modifier.fillMaxWidth()
                    )
                    Text(
                        text = "Deadline preview: ${state.draftHoursAhead}h from now",
                        style = MaterialTheme.typography.bodySmall
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(
                            onClick = { onUpdateDraft(null, null, null, "manual_proof") },
                            modifier = Modifier.heightIn(min = 48.dp)
                        ) {
                            Text(if (state.draftMode == "manual_proof") "Proof (Selected)" else "Manual Proof")
                        }
                        if (state.showUnfinishedModes || state.draftMode == "log_rule") {
                            OutlinedButton(
                                onClick = { onUpdateDraft(null, null, null, "log_rule") },
                                modifier = Modifier.heightIn(min = 48.dp)
                            ) {
                                Text(if (state.draftMode == "log_rule") "Goal Rule (Selected)" else "Goal Rule")
                            }
                        }
                    }
                    Text(
                        text = if (state.draftMode == "manual_proof") {
                            "Requirement: Private one-time proof review by challenger."
                        } else {
                            "Requirement: Private goal log rule evaluated privately."
                        },
                        style = MaterialTheme.typography.bodySmall
                    )
                    if (availableMembers.isNotEmpty()) {
                        Text(text = "Select invitees", style = MaterialTheme.typography.labelLarge)
                        availableMembers.forEach { (id, label) ->
                            val selected = id in state.selectedParticipantIds
                            OutlinedButton(
                                onClick = { onToggleParticipant(id) },
                                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                            ) {
                                Text(if (selected) "Selected: $label" else "Invite: $label")
                            }
                        }
                    }
                    Button(
                        onClick = { onCreateChallenge(circleId) },
                        enabled = !state.loading && circleId.isNotEmpty(),
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                    ) {
                        Text("Send Challenge")
                    }
                }
            }

            if (availableGoals.isNotEmpty()) {
                item(key = "goal_selector") {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(text = "Private Goal Selector (for Goal Rule accepts)", style = MaterialTheme.typography.labelLarge)
                        availableGoals.forEach { (gid, title) ->
                            OutlinedButton(
                                onClick = { onSelectGoal(gid) },
                                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                            ) {
                                Text(if (state.selectedGoalId == gid) "Bound: $title" else "Bind: $title")
                            }
                        }
                    }
                }
            }

            state.error?.let { err ->
                item(key = "error") {
                    Text(text = err, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                }
            }
            state.statusBanner?.let { banner ->
                item(key = "banner") {
                    Text(text = banner, style = MaterialTheme.typography.bodyMedium)
                }
            }

            item(key = "pending_header") {
                HorizontalDivider()
                Text(text = "Pending Invitations (${state.pendingAttempts.size})", style = MaterialTheme.typography.titleMedium)
            }
            items(state.pendingAttempts, key = { "pending_${it.attemptId}" }) { attempt ->
                AttemptRow(
                    attempt = attempt,
                    remainingSeconds = remainingSecondsProvider(attempt.deadline),
                    onAccept = { onDecideAttempt(attempt.attemptId, "accept", attempt.deadline) },
                    onDecline = { onDecideAttempt(attempt.attemptId, "decline", attempt.deadline) },
                    onReport = { onReportParty(attempt.reviewerId) },
                    onBlock = { onBlockParty(attempt.reviewerId) }
                )
            }

            item(key = "active_header") {
                HorizontalDivider()
                Text(text = "Active Challenges (${state.activeAttempts.size})", style = MaterialTheme.typography.titleMedium)
            }
            items(state.activeAttempts, key = { "active_${it.attemptId}" }) { attempt ->
                AttemptRow(
                    attempt = attempt,
                    remainingSeconds = remainingSecondsProvider(attempt.deadline),
                    onAccept = null,
                    onDecline = null,
                    onReport = { onReportParty(attempt.reviewerId) },
                    onBlock = { onBlockParty(attempt.reviewerId) }
                )
            }

            item(key = "resolved_header") {
                HorizontalDivider()
                Text(text = "Resolved (${state.resolvedAttempts.size})", style = MaterialTheme.typography.titleMedium)
            }
            items(state.resolvedAttempts, key = { "resolved_${it.attemptId}" }) { attempt ->
                AttemptRow(
                    attempt = attempt,
                    remainingSeconds = 0L,
                    onAccept = null,
                    onDecline = null,
                    onReport = { onReportParty(attempt.reviewerId) },
                    onBlock = { onBlockParty(attempt.reviewerId) }
                )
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

@Composable
private fun AttemptRow(
    attempt: AttemptViewDto,
    remainingSeconds: Long,
    onAccept: (() -> Unit)?,
    onDecline: (() -> Unit)?,
    onReport: () -> Unit,
    onBlock: () -> Unit
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .semantics {
                contentDescription = "Challenge ${attempt.conditions}, status ${attempt.state}"
            },
        verticalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        Text(text = attempt.conditions, style = MaterialTheme.typography.bodyLarge)
        attempt.stakes?.let { Text(text = "Stakes: $it", style = MaterialTheme.typography.bodySmall) }
        Text(
            text = "Status: ${attempt.state} | Mode: ${attempt.mode} | Time left: ${remainingSeconds}s",
            style = MaterialTheme.typography.bodySmall
        )
        if (onAccept != null && onDecline != null) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = onAccept, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text("Accept")
                }
                OutlinedButton(onClick = onDecline, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text("Decline")
                }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = onReport, modifier = Modifier.heightIn(min = 48.dp)) {
                Text("Report")
            }
            OutlinedButton(onClick = onBlock, modifier = Modifier.heightIn(min = 48.dp)) {
                Text("Block")
            }
        }
        HorizontalDivider()
    }
}
