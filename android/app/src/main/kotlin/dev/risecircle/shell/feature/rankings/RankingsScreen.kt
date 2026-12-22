package dev.risecircle.shell.feature.rankings

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Surface
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import dev.risecircle.shell.core.ui.RiseSpace
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.risecircle.shell.core.ui.InteractiveProgress
import dev.risecircle.shell.core.ui.JournalField
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.feature.challenges.TeamProposal

@Composable
internal fun RankingsScreen(
    state: RankingsUiState, onSelectFormat: (CompetitionFormat) -> Unit, onSelectWeek: (String) -> Unit,
    onDecideInvite: (String, String) -> Unit, onRefresh: () -> Unit, onBack: () -> Unit,
    names: Map<String, String> = emptyMap(), actor: String = "", propose: (TeamProposal) -> Unit = {}
) {
    var history by remember { mutableStateOf(false) }
    var expand by remember { mutableStateOf(false) }
    var plan by remember { mutableStateOf(false) }
    var guests by remember { mutableStateOf(emptySet<String>()) }
    var title by remember { mutableStateOf("") }
    val board = state.rankings
    val week = board?.weekStart?.let(::nextMonday)
    val me = board?.entries?.find { it.principalId == actor }
    JournalPage("Rankings", board?.let { "Week of ${it.weekStart} · " +
        if (it.provisional) "Provisional" else "Settled" }, onBack, brand = true) {
        loadNotice(state.loading, state.error, onRefresh, state.notice)
        if (state.loading || state.error != null || board == null) return@JournalPage
        item {
            if (me != null) SectionTitle("You’re #${me.rank} · ${me.score} points")
            if (board.provisional) QuietText("Places can change while reviews, edits or appeals settle.")
            state.dailyScore?.let { day ->
                InteractiveProgress("${day.date} · ${day.total} of 60 points", day.total / 60f) { expand = !expand }
                QuietText("Wins · ${day.winPoints} points")
                QuietText(if (day.usageAvailable && day.usagePoints != null) "Lower use · ${day.usagePoints} points"
                    else "Lower use · unavailable")
                if (day.provisional) QuietText("Today’s score is provisional.")
            }
            if (state.selectedWeek == null && state.dailyScore == null) QuietText("Daily score unavailable")
            QuietAction(if (expand) "Hide scoring" else "How scoring works") { expand = !expand }
            if (expand) {
                QuietText("Your best three wins per day in each circle count. A verified win earns 10 points and 10 XP. An unreviewed pass earns 5 of each.")
                QuietText("A fully measured day can add up to 30 points for lower use. Missing usage stays unavailable. No penalty for a missed win.")
                QuietText("Pairs and teams use the locked roster average. Missing members contribute zero. Weekly resets keep XP and badges.")
            }
        }
        item {
            SectionTitle("${state.selectedFormat.label} standings")
            CompetitionFormat.entries.forEach { format ->
                if (format == state.selectedFormat) {
                    Surface(
                        modifier = Modifier.fillMaxWidth().semantics(mergeDescendants = true) { selected = true },
                        shape = MaterialTheme.shapes.medium,
                        color = MaterialTheme.colorScheme.primaryContainer,
                        contentColor = MaterialTheme.colorScheme.onPrimaryContainer
                    ) {
                        Text(format.label + " · selected", Modifier.padding(RiseSpace.inset),
                            style = MaterialTheme.typography.labelLarge)
                    }
                } else {
                    QuietAction(format.label) { onSelectFormat(format) }
                }
            }
            QuietAction(if (history) "Hide weeks" else "Change week") { history = !history }
            if (history) QuietAction("Current week") { history = false; onSelectWeek("") }
        }
        if (history) items(state.weeks, key = { it.weekStart }) { w ->
            QuietAction(w.weekStart + if (w.provisional) " · provisional" else " · settled") {
                history = false
                onSelectWeek(w.weekStart)
            }
        }
        if (board.entries.isEmpty() && board.teamEntries.isEmpty()) item {
            QuietText("No standings in this format yet.")
        }
        if (board.format == "individual") items(board.entries, key = { it.principalId }) { entry ->
            Standing(entry.rank, if (actor == entry.principalId) "You" else names[entry.principalId] ?: "Name unavailable",
                "${entry.score} points", state.previousRanks[entry.principalId])
        } else items(board.teamEntries, key = { it.rosterId }) { entry ->
            Standing(entry.rank, entry.teamName ?: "Unnamed ${board.format}", "${entry.displayScore} average",
                state.previousRanks[entry.rosterId])
        }
        state.progression?.let { xp ->
            item {
                SectionTitle("Your progress")
                Text("${xp.xpTotal} lifetime XP · ${xp.verifiedWinCount} verified wins")
                if (xp.badges.isEmpty()) QuietText("Your first counted verified win earns a badge.")
            }
            items(xp.badges, key = { it.badgeCode }) {
                Text(it.badgeCode.replace('_', ' ').replaceFirstChar { c -> c.uppercase() })
                QuietText("Earned ${it.grantedAt}")
            }
        }
        items(state.invites, key = { it.inviteId }) { invite ->
            SectionTitle(invite.teamName ?: "${invite.format} invitation")
            QuietText("From ${names[invite.inviterId] ?: "a circle member"} · ${invite.weekStart}")
            QuietAction("Accept invitation") { onDecideInvite(invite.inviteId, "accept") }
            QuietAction("Decline invitation") { onDecideInvite(invite.inviteId, "decline") }
        }
        if (week != null && state.selectedWeek == null) {
            item { QuietAction(if (plan) "Close roster" else "Plan a pair or team") { plan = !plan } }
            if (plan) {
                item {
                    SectionTitle("Week of $week")
                    QuietText("Choose one friend for a pair or 2–9 for a team. Everyone opts in before the week starts. One roster per circle.")
                    JournalField("Optional name", title, 64) { title = it }
                }
                items(names.keys.filter { it != actor }, key = { "invite-$it" }) { id ->
                    val chosen = id in guests
                    QuietAction((if (chosen) "Remove " else "Invite ") + names[id], chosen || guests.size < 9) {
                        guests = if (chosen) guests - id else guests + id
                    }
                }
                item {
                    MagneticButton("Send invitations", {
                        propose(TeamProposal(if (guests.size == 1) "pair" else "team", week,
                            guests.toList(), title.trim().ifEmpty { null }))
                        plan = false
                        guests = emptySet()
                        title = ""
                    }, Modifier.fillMaxWidth(), guests.isNotEmpty() && names.keys.containsAll(guests))
                }
            }
        }
        item { QuietAction("Refresh", action = onRefresh) }
    }
}

@Composable
private fun Standing(rank: Int, label: String, score: String, previous: Int?) {
    Text("#$rank · $label", style = MaterialTheme.typography.titleMedium)
    QuietText(score)
    if (previous != null) QuietText(describeRankMovement(rank, previous) + " since last refresh")
    HorizontalDivider()
}
