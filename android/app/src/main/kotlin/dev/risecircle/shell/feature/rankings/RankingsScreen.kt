package dev.risecircle.shell.feature.rankings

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
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

@Composable
fun RankingsScreen(
    state: RankingsUiState,
    onSelectFormat: (CompetitionFormat) -> Unit,
    onSelectWeek: (String) -> Unit,
    onDecideInvite: (String, String) -> Unit,
    onRefresh: () -> Unit,
    onBack: () -> Unit
) {
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background
    ) { padding ->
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
                        text = "Rankings",
                        style = MaterialTheme.typography.headlineMedium,
                        modifier = Modifier.semantics { heading() }
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        TextButton(onClick = onRefresh) { Text("Refresh") }
                        TextButton(onClick = onBack) { Text("Back") }
                    }
                }
            }

            if (state.conflictMessage != null) {
                item(key = "conflict_banner") {
                    Surface(
                        color = MaterialTheme.colorScheme.errorContainer,
                        shape = MaterialTheme.shapes.medium
                    ) {
                        Column(Modifier.fillMaxWidth().padding(12.dp)) {
                            Text(
                                text = state.conflictMessage,
                                color = MaterialTheme.colorScheme.onErrorContainer,
                                style = MaterialTheme.typography.bodyMedium
                            )
                            Spacer(Modifier.height(4.dp))
                            OutlinedButton(onClick = onRefresh) { Text("Sync latest") }
                        }
                    }
                }
            }

            if (state.error != null) {
                item(key = "error_banner") {
                    Text(
                        text = state.error,
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodyMedium
                    )
                }
            }

            item(key = "format_tabs") {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    CompetitionFormat.entries.forEach { fmt ->
                        FilterChip(
                            selected = state.selectedFormat == fmt,
                            onClick = { onSelectFormat(fmt) },
                            label = { Text(fmt.label) }
                        )
                    }
                }
            }

            if (state.weeks.isNotEmpty()) {
                item(key = "week_selector") {
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(state.weeks, key = { it.weekStart }) { wk ->
                            val statusWord = if (wk.provisional) "Provisional" else "Closed"
                            FilterChip(
                                selected = state.selectedWeek == wk.weekStart ||
                                    (state.selectedWeek == null && state.rankings?.weekStart == wk.weekStart),
                                onClick = { onSelectWeek(wk.weekStart) },
                                label = { Text("${wk.weekKey} ($statusWord)") }
                            )
                        }
                    }
                }
            }

            state.rankings?.let { board ->
                item(key = "board_status") {
                    val statusLabel = if (board.provisional) {
                        "Provisional week — scores may still update"
                    } else {
                        "Closed week (rev ${board.revision})"
                    }
                    Text(
                        text = "${board.weekKey} • $statusLabel",
                        style = MaterialTheme.typography.labelLarge,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }

            state.dailyScore?.let { daily ->
                item(key = "daily_explanation") {
                    Surface(
                        color = MaterialTheme.colorScheme.surface,
                        shape = MaterialTheme.shapes.medium
                    ) {
                        Column(Modifier.fillMaxWidth().padding(16.dp)) {
                            Text(
                                text = "Today's scoring (${daily.localDate})",
                                style = MaterialTheme.typography.titleMedium,
                                modifier = Modifier.semantics { heading() }
                            )
                            Spacer(Modifier.height(6.dp))
                            val ratio = (daily.totalPoints.coerceIn(0, 60)) / 60f
                            LinearProgressIndicator(
                                progress = { ratio },
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .semantics {
                                        progressBarRangeInfo = ProgressBarRangeInfo(
                                            current = daily.totalPoints.toFloat(),
                                            range = 0f..60f
                                        )
                                    }
                            )
                            Spacer(Modifier.height(8.dp))
                            Text(
                                text = "Challenge wins: ${daily.winPoints}/30 pts (best 3 wins/day cap; " +
                                    "10 pts verified, 5 pts unreviewed)",
                                style = MaterialTheme.typography.bodyMedium
                            )
                            Text(
                                text = if (daily.usageAvailable && daily.usagePoints != null) {
                                    "Usage bonus: ${daily.usagePoints}/30 pts"
                                } else {
                                    "Usage bonus: Unavailable (not inferred as zero)"
                                },
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }
            }

            state.progression?.let { prog ->
                item(key = "progression") {
                    Column(Modifier.fillMaxWidth()) {
                        Text(
                            text = "Lifetime XP: ${prog.xpTotal} • Verified wins: ${prog.verifiedWinCount}",
                            style = MaterialTheme.typography.titleSmall
                        )
                        if (prog.badges.isNotEmpty()) {
                            Spacer(Modifier.height(8.dp))
                            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                items(prog.badges, key = { it.badgeCode }) { badge ->
                                    Surface(
                                        color = MaterialTheme.colorScheme.secondaryContainer,
                                        shape = MaterialTheme.shapes.small
                                    ) {
                                        Text(
                                            text = badge.badgeCode,
                                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                                            style = MaterialTheme.typography.labelMedium
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }

            val pendingInvites = state.invites.filter { it.status == "pending" }
            if (pendingInvites.isNotEmpty()) {
                item(key = "invites_heading") {
                    Text(
                        text = "Pair & team invitations",
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.semantics { heading() }
                    )
                }
                items(pendingInvites, key = { it.inviteId }) { inv ->
                    Surface(
                        color = MaterialTheme.colorScheme.surface,
                        shape = MaterialTheme.shapes.medium
                    ) {
                        Column(Modifier.fillMaxWidth().padding(12.dp)) {
                            Text(
                                text = "${inv.teamName ?: inv.format.uppercase()} • Week ${inv.weekStart}",
                                style = MaterialTheme.typography.bodyLarge
                            )
                            Spacer(Modifier.height(8.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(onClick = { onDecideInvite(inv.inviteId, "accept") }) {
                                    Text("Accept")
                                }
                                OutlinedButton(onClick = { onDecideInvite(inv.inviteId, "decline") }) {
                                    Text("Decline")
                                }
                            }
                        }
                    }
                }
            }

            val board = state.rankings
            if (board == null || (board.format == "individual" && board.entries.isEmpty()) ||
                (board.format != "individual" && board.teamEntries.isEmpty())
            ) {
                item(key = "empty_board") {
                    Text(
                        text = if (state.loading) "Loading standings..." else "No standings yet for this week.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            } else if (board.format == "individual") {
                items(board.entries, key = { it.principalId }) { entry ->
                    val movement = describeRankMovement(entry.rank, state.previousRanks[entry.principalId])
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column {
                            Text("#${entry.rank} • ${entry.principalId.take(8)}", style = MaterialTheme.typography.bodyLarge)
                            Text(movement, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Text("${entry.score} pts", style = MaterialTheme.typography.titleMedium)
                    }
                    HorizontalDivider()
                }
            } else {
                items(board.teamEntries, key = { it.rosterId }) { entry ->
                    val movement = describeRankMovement(entry.rank, state.previousRanks[entry.rosterId])
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column {
                            Text(
                                "#${entry.rank} • ${entry.teamName ?: entry.teamId.take(8)}",
                                style = MaterialTheme.typography.bodyLarge
                            )
                            Text(
                                "$movement • ${entry.numerator}/${entry.denominator} avg",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                        Text("${entry.displayScore} pts", style = MaterialTheme.typography.titleMedium)
                    }
                    HorizontalDivider()
                }
            }
        }
    }
}
