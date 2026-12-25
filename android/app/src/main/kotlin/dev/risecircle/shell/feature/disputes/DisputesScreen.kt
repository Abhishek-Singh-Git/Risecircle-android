package dev.risecircle.shell.feature.disputes

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.risecircle.shell.core.ui.JournalField
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.SectionTitle
import java.util.UUID

@Composable
fun DisputesScreen(
    state: DisputesUiState, attemptId: String, caseId: String?,
    onUpdateStatement: (String) -> Unit, onOpenAppeal: (String) -> Unit,
    onSubmitStatement: (String) -> Unit, onBack: () -> Unit,
    modifier: Modifier = Modifier, lookup: (String) -> Unit = {}, retry: () -> Unit = {}
) {
    var ref by remember(caseId) { mutableStateOf(caseId.orEmpty()) }
    val case = state.dispute
    JournalPage("Appeal & Dispute", "Only written statements, decisions and timestamps are reviewed. No proof is retained.", onBack, modifier) {
        if (state.loading) { item { PageStatus("Checking your case…") }; return@JournalPage }
        state.error?.let { message ->
            item {
                PageStatus(message, true)
                QuietAction("Check appeal again", true) { ref = ""; retry() }
            }
        }
        if (case != null) {
            item {
                SectionTitle(case.status.replace('_', ' '))
                if (case.provisional) QuietText("Credit is provisional.")
                QuietText("Opened ${case.openedAt} · ${case.initialOutcome.replace('_', ' ')}")
                QuietText("You can reopen this appeal from the challenge result.")
                SelectionContainer { Text(case.caseId) }
                case.resultingOutcome?.let { Text("Outcome · ${it.replace('_', ' ')}") }
                case.decisionRationale?.let { Text(it) }
                case.closedAt?.let { QuietText("Closed $it") }
                if (case.closedAt == null) QuietText("Statements due ${case.statementDueAt}. Review target ${case.reviewTargetAt}.")
                QuietAction("Refresh status") { lookup(case.caseId) }
            }
            items(case.statements, key = { it.partyId }) { statement ->
                SectionTitle(statement.role)
                Text(statement.body)
                QuietText(statement.updatedAt)
            }
        }
        if (case?.status in setOf("open", "assigned") || (case == null && caseId == null && ref.isBlank() && state.error == null)) item {
            if (case == null) QuietText("You can open one appeal within 48 hours of a result.")
            OutlinedTextField(state.draftStatement, onUpdateStatement, Modifier.fillMaxWidth(),
                label = { Text("Written statement · up to 1,000 characters") })
            MagneticButton(if (case == null) "Open Appeal" else "Update statement", {
                if (case == null) onOpenAppeal(attemptId) else onSubmitStatement(case.caseId)
            }, Modifier.fillMaxWidth(), state.draftStatement.isNotBlank())
        }
        if (case == null) item {
            SectionTitle("Existing appeal")
            JournalField("Case reference", ref, 36) { ref = it }
            QuietAction("Check status", runCatching { UUID.fromString(ref).toString().equals(ref, true) }.getOrDefault(false)) {
                lookup(ref.lowercase())
            }
        }
    }
}
