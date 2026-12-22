package dev.risecircle.shell.feature.today

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.risecircle.shell.R
import dev.risecircle.shell.core.ui.CelebrationOverlay
import dev.risecircle.shell.core.ui.ExpandableCard
import dev.risecircle.shell.core.ui.InteractiveProgress
import dev.risecircle.shell.core.ui.JournalField
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.Landscape
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.core.ui.localTimestamp
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

@Composable
internal fun TodayScreen(
    state: TodayUiState, refresh: () -> Unit, log: (String, Int) -> Unit,
    edit: (String, Int, Long) -> Unit, delete: (String) -> Unit, discard: (String) -> Unit,
    retry: (PendingLogEntry) -> Unit, goals: () -> Unit, wellbeing: () -> Unit,
    recovery: () -> Unit, circles: () -> Unit, inbox: () -> Unit
) {
    val day = remember(state.localDate) {
        runCatching { LocalDate.parse(state.localDate).format(DateTimeFormatter.ofLocalizedDate(FormatStyle.FULL)) }
            .getOrNull()
    }
    var expanded by remember(state.localDate) { mutableStateOf<String?>(null) }
    val next = state.instances.firstOrNull { !it.kept }
    Box {
        JournalPage("Today", day, null, brand = true) {
            loadNotice(state.loading, state.error, refresh, state.notice)
            if (day != null) {
                item("progress") {
                    val count = state.instances.count { it.kept }
                    when {
                        state.instances.isEmpty() -> {
                            Landscape(R.drawable.rise_day, "PRIVATE GOALS", "Start small", "Choose one thing you’d like to do today.")
                            MagneticButton("Create a goal", goals, Modifier.fillMaxWidth().padding(top = RiseSpace.inset))
                        }
                        else -> Landscape(R.drawable.rise_day, "DAILY GOALS", "$count of " + state.instances.size,
                            if (next == null) "Today’s targets are met." else "One small step at a time.")
                    }
                }
            }
            if (state.pending.isNotEmpty()) item("pending") {
                SectionTitle("Waiting for confirmation")
                QuietText("Only confirmed entries count toward your goals.")
            }
            items(state.pending, key = { "pending-" + it.clientUuid }) { entry ->
                val title = state.instances.find { it.goalId == entry.goalId }?.title ?: "Activity"
                Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                    Text("$title · " + entry.amount + " · " + entry.localDate)
                    QuietText(when {
                        entry.staleDateConflict -> "Date or entry conflict. Check your activity before discarding."
                        entry.deniedStatus != null -> "Entry declined. Review the original goal and date."
                        else -> "Pending sync. A retry uses the same entry."
                    })
                    if (!entry.staleDateConflict && entry.localDate == state.localDate) QuietAction("Retry $title", !state.loading) { retry(entry) }
                    ConfirmRemoval("Discard pending entry", "This removes the local copy. Check for any confirmed activity first.",
                        !state.loading) { discard(entry.clientUuid) }
                    HorizontalDivider()
                }
            }
            if (day != null && state.instances.isNotEmpty() && state.feed.isEmpty() && state.error == null) {
                item("emptyFeed") { QuietText("Your private activity will appear here after your first entry.") }
            }
            if (state.instances.isNotEmpty()) item("goals") { SectionTitle("Your goals") }
            items(state.instances, key = { "goal-" + it.id }) { row ->
                val ready = !state.loading && state.pending.none { it.goalId == row.goalId }
                val label = row.title + " · " + row.loggedTotal + " of " + row.targetSnapshot + " " + row.unit
                Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                    InteractiveProgress(label + if (row.kept) " · Target met" else " · Log progress",
                        row.loggedTotal.toFloat() / row.targetSnapshot.coerceAtLeast(1)) {
                        expanded = if (expanded == row.id || (expanded == null && next?.id == row.id)) "" else row.id
                    }
                    if (row.currentStreak > 0) QuietText(row.currentStreak.toString() + " days in a row")
                    if (expanded == row.id || (expanded == null && next?.id == row.id)) {
                        if (!ready && !state.loading) QuietText("Check the pending entry first.") else {
                            var amount by remember(row.id, row.loggedTotal) { mutableStateOf("") }
                            JournalField("Amount in " + row.unit, amount, 5, numeric = true) { amount = it }
                            val number = amount.toIntOrNull() ?: 0
                            MagneticButton("Log " + row.title, { log(row.goalId, number) },
                                Modifier.fillMaxWidth(), ready && number in 1..10000)
                        }
                    }
                    HorizontalDivider()
                }
            }
            if (day == null || state.instances.isNotEmpty()) item("manage") { PageLink("Manage goals", goals) }
            if (state.feed.isNotEmpty()) item("recent") {
                SectionTitle("Private activity")
                QuietText("You can edit an entry for 24 hours. Its original day stays the same.")
            }
            items(state.feed, key = { "activity-" + it.id }) { row ->
                val label = row.goalTitle + " · " + row.amount + " " + row.unit
                ExpandableCard(label, expanded == row.id, { expanded = if (expanded == row.id) null else row.id }) {
                    QuietText(localTimestamp(row.loggedAt))
                    var amount by remember(row.id, row.version) { mutableStateOf(row.amount.toString()) }
                    JournalField("Change amount", amount, 5, numeric = true) { amount = it }
                    val number = amount.toIntOrNull() ?: 0
                    QuietAction("Update entry", !state.loading && number in 1..10000 && number != row.amount) {
                        edit(row.id, number, row.version)
                    }
                    ConfirmRemoval("Delete entry", "This can change your streak.", !state.loading) { delete(row.id) }
                }
            }
            item("private") {
                SectionTitle("A moment for yourself")
                PageLink("Screen time", wellbeing, "Private to this device")
                PageLink("Breathing & focus", recovery, "Take a short break at your own pace")
                SectionTitle("Together")
                PageLink("Circles", circles, "Partners, agreements and support")
                PageLink("Inbox", inbox)
                if (state.error == null) QuietAction("Refresh today", !state.loading, refresh)
            }
        }
        CelebrationOverlay(state.milestones)
    }
}

@Composable
internal fun ConfirmRemoval(label: String, detail: String, enabled: Boolean, action: () -> Unit) {
    var confirm by remember { mutableStateOf(false) }
    if (confirm) {
        QuietText(detail)
        QuietAction("Confirm · $label", enabled) { confirm = false; action() }
        QuietAction("Cancel") { confirm = false }
    } else QuietAction(label, enabled) { confirm = true }
}
