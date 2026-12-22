package dev.risecircle.shell.feature.partners

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.risecircle.shell.core.network.MemberView
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.core.ui.localTimestamp

@Composable
internal fun PartnersScreen(
    name: String, circleId: String, me: String, people: List<MemberView>, date: String,
    state: PartnersUiState, change: (String, String, Boolean) -> Unit,
    refresh: () -> Unit, back: () -> Unit
) {
    val rows = state.assignments.filter { it.circleId == circleId && (it.helperId == me || it.doerId == me) }
    var choice by remember(date, state.revision) { mutableStateOf<Boolean?>(null) }
    JournalPage("Daily partners", "$name · An assignment never grants access.", back) {
        loadNotice(state.loading, state.error, refresh, state.notice)
        if (date.isNotBlank()) item("availability") {
            SectionTitle("Can you help today?")
            QuietText("Opt in for $date. You can support up to two people a day or step back at any time.")
            QuietAction("I’m available", !state.loading) { choice = true }
            QuietAction("Step back today", !state.loading) { choice = false }
            choice?.let { available ->
                MagneticButton(if (available) "Confirm availability" else "Confirm withdrawal",
                    { change(circleId, date, available) }, Modifier.fillMaxWidth(), !state.loading)
            }
        }
        item("assignments") {
            SectionTitle("Assignments")
            if (!state.loading && state.error == null && rows.isEmpty()) QuietText("No partner assigned here yet.")
        }
        items(rows, key = { it.id }) { row ->
            val helping = row.helperId == me
            val otherId = if (helping) row.doerId else row.helperId
            val other = people.find { it.principalId == otherId }?.displayName ?: "Member unavailable"
            Text((if (helping) "Helping · " else "Helper · ") + other)
            QuietText(row.localDate + " · " + row.state + " · Ends " + localTimestamp(row.expiresAt))
            HorizontalDivider()
        }
        if (state.error == null) item("refresh") { QuietAction("Refresh assignments", !state.loading, refresh) }
    }
}
