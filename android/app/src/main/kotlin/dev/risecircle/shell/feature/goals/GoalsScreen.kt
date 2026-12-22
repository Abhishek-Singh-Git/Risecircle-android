package dev.risecircle.shell.feature.goals

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.risecircle.shell.core.ui.JournalField
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.feature.today.ConfirmRemoval

@Composable
internal fun GoalsScreen(
    state: GoalsUiState, refresh: () -> Unit, create: (String, Int, String) -> Unit,
    update: (String, String?, Int?, Long) -> Unit, delete: (String) -> Unit, back: () -> Unit,
    history: ((String) -> Unit)? = null
) {
    var editing by remember(state.revision) { mutableStateOf<String?>(null) }
    val current = state.goals.find { it.id == editing }
    var title by remember(current, state.revision) { mutableStateOf(current?.title.orEmpty()) }
    var target by remember(current, state.revision) {
        mutableStateOf((current?.nextDayTarget ?: current?.target)?.toString().orEmpty())
    }
    var unit by remember(current, state.revision) { mutableStateOf(current?.unit ?: "count") }
    val number = target.toIntOrNull() ?: 0
    val list = rememberLazyListState()
    LaunchedEffect(editing) { if (editing != null) list.scrollToItem(0) }
    JournalPage("My goals", "Only you can see these. Every goal starts today.", back, list = list) {
        loadNotice(state.loading, state.error, refresh, state.notice)
        if (current != null || editing == null) item("form") {
            Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                SectionTitle(if (current == null) "A new daily goal" else "Edit " + current.title)
                JournalField("Goal name", title, 100, enabled = !state.loading) { title = it }
                JournalField("Daily target · 1 to 10,000", target, 5, true, !state.loading) { target = it }
                if (current == null) {
                    QuietAction(if (unit == "count") "Unit · Count. Switch to minutes" else "Unit · Minutes. Switch to count",
                        !state.loading) { unit = if (unit == "count") "minutes" else "count" }
                } else QuietText("New targets in $unit take effect tomorrow.")
                MagneticButton(if (current == null) "Create goal" else "Save changes", {
                    if (current == null) create(title, number, unit)
                    else update(current.id, title, number.takeIf { it != (current.nextDayTarget ?: current.target) }, current.version)
                }, Modifier.fillMaxWidth(), !state.loading && state.error == null && validTitle(title) &&
                    number in 1..10000 && (current == null || title.trim() != current.title ||
                    number != (current.nextDayTarget ?: current.target)))
                if (current != null) {
                    if (history != null) PageLink("View goal history", { history(current.id) })
                    QuietAction("Cancel edit") { editing = null }
                    ConfirmRemoval("Delete goal", "Remove this goal from your daily checklist?", !state.loading) {
                        delete(current.id)
                    }
                }
            }
        }
        if (state.goals.isNotEmpty()) item("list") { SectionTitle("Your routine") }
        items(state.goals, key = { it.id }) { goal ->
            PageLink(goal.title, { editing = goal.id },
                goal.target.toString() + " " + goal.unit + (goal.nextDayTarget?.let { " · Tomorrow $it" } ?: ""),
                enabled = !state.loading)
        }
    }
}

@Composable
internal fun GoalHistoryScreen(
    state: HistoryState, refresh: () -> Unit, recovery: () -> Unit, dismiss: () -> Unit, back: () -> Unit
) {
    val history = state.history
    JournalPage("Goal history", "Only closed days can reset a streak.", back) {
        loadNotice(history == null && state.error == null, state.error, refresh)
        if (history != null) {
            item("streak") {
                SectionTitle(history.streak.toString() + if (history.streak == 1) " day in a row" else " days in a row")
                if (history.items.isEmpty()) QuietText("No daily entries yet.")
            }
            if (state.offer) item("choice") {
                PageStatus("Want to take a short break before your next step?")
                PrimaryAction("Choose breathing or focus", recovery)
                QuietAction("Not now", action = dismiss)
            }
            items(history.items, key = { it.localDate }) { row ->
                Text(row.localDate + " · " + row.amount + " of " + row.target)
                QuietText(when {
                    row.kept -> "Target met"
                    row.closed -> "Day closed"
                    else -> "Still open"
                })
                HorizontalDivider()
            }
        }
    }
}
