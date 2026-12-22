package dev.risecircle.shell.feature.wellbeing.intervention

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import dev.risecircle.shell.core.ui.JournalField
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.feature.consent.ConsentUiState

@Composable
internal fun BudgetScreen(
    state: InterventionUiState, privacy: ConsentUiState, save: (List<InterventionRuleDto>) -> Unit,
    hide: (List<String>) -> Unit, back: () -> Unit
) {
    var app by remember { mutableStateOf("") }
    var minutes by remember { mutableStateOf("") }
    var hidden by remember { mutableStateOf("") }
    var rules by remember(state.revision) { mutableStateOf(state.rules) }
    var hiding by remember(privacy.revision) { mutableStateOf(privacy.hiddenPackages) }
    var review by remember(rules, hiding) { mutableStateOf<String?>(null) }
    val busy = state.loading || privacy.loading
    JournalPage("Budgets & privacy", "These settings send the package names you type to RiseCircle. Usage events stay private.", back) {
        item("explain") {
            PageStatus("Existing lists can’t be fetched here. Saving replaces the whole selected list, including entries set on another device.")
            SectionTitle("Daily budgets")
            QuietText("Enter an Android package name, such as com.example.reader. A budget doesn’t block an app.")
            QuietText("With fresh observations and permission, support can progress from a reminder to a nudge and a partner alert. " +
                "No automatic escalation or app control is running here.")
        }
        items(rules, key = { "rule-" + it.appPackage }) { row ->
            QuietAction("Remove " + row.appPackage + " · " + row.dailyBudgetMinutes + " min", !busy) { rules = rules - row }
        }
        item("budget") {
            Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                JournalField("App package", app, 160, enabled = !busy) { app = it }
                JournalField("Minutes · 5 to 480", minutes, 3, true, !busy) { minutes = it }
                val value = minutes.toIntOrNull() ?: 0
                QuietAction("Add to budget list", !busy && validPackage(app) && value in 5..480 &&
                    rules.size < 100 && rules.none { it.appPackage == app }) {
                    rules = rules + InterventionRuleDto(app, value)
                    app = ""
                    minutes = ""
                }
                if (review == "budget") {
                    PageStatus("Replace every budget with the " + rules.size + " entries above? An empty list clears all budgets.")
                    QuietAction("Confirm budget replacement", !busy) { review = null; save(rules) }
                    QuietAction("Cancel") { review = null }
                } else QuietAction("Review budget replacement", !busy && app.isEmpty() && minutes.isEmpty()) { review = "budget" }
                if (state.loading) PageStatus("Saving budgets…")
                state.errorMessage?.let { PageStatus(it, true) }
                if (state.revision > 0 && state.errorMessage == null && !state.loading && state.rules == rules) PageStatus("Budgets saved.")
            }
        }
        item("privacy") {
            SectionTitle("Hidden apps")
            Text("Hidden apps override permission to share app details. Any separately shared total would still include hidden use.")
        }
        items(hiding, key = { "hidden-$it" }) { pkg ->
            QuietAction("Remove $pkg from this list", !busy) { hiding = hiding - pkg }
        }
        item("hidden") {
            Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                JournalField("Package to hide", hidden, 160, enabled = !busy) { hidden = it }
                QuietAction("Add to hidden list", !busy && validPackage(hidden) && hidden !in hiding && hiding.size < 200) {
                    hiding = hiding + hidden
                    hidden = ""
                }
                if (review == "hidden") {
                    PageStatus("Replace the entire hidden list with " + hiding.size +
                        " entries? Omitted apps will no longer be hidden. An empty list removes all hiding.", true)
                    QuietAction("Confirm hidden list replacement", !busy) { review = null; hide(hiding) }
                    QuietAction("Cancel") { review = null }
                } else QuietAction("Review hidden list replacement", !busy && hidden.isEmpty()) { review = "hidden" }
                if (privacy.loading) PageStatus("Saving hidden list…")
                privacy.notice?.let { PageStatus(it) }
                privacy.error?.let { PageStatus(it, true) }
            }
        }
    }
}
