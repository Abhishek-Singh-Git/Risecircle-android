package dev.risecircle.shell.feature.consent

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import dev.risecircle.shell.core.concurrency.Clock
import dev.risecircle.shell.core.network.MemberView
import dev.risecircle.shell.core.ui.JournalField
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.core.ui.localTimestamp

@Composable
internal fun ConsentScreen(
    circleId: String, name: String, actor: String, people: List<MemberView>,
    state: ConsentUiState, model: ConsentViewModel, clock: Clock, back: () -> Unit
) {
    val contracts = state.contracts.filter { it.circleId == circleId }
    val names = people.associate { it.principalId to it.displayName }
    var helper by remember(state.revision, people) { mutableStateOf<String?>(null) }
    var replacing by remember(state.revision, people) { mutableStateOf<ContractViewDto?>(null) }
    var days by remember(helper) { mutableStateOf("") }
    var preview by remember(helper, days, state.selectedScopes) { mutableStateOf<String?>(null) }
    var choosing by remember(state.revision) { mutableStateOf(false) }
    val enabled = !state.loading && state.error == null
    val suggestions = people.filter { it.principalId != actor }
    JournalPage("Agreements", name + " · Either person can withdraw at any time.", back) {
        loadNotice(state.loading, state.error, model::refresh, state.notice)
        if (state.pendingRevocations.isNotEmpty()) item("pending") {
            PageStatus("Withdrawal awaiting confirmation. The other person may still have access.", true)
        }
        if (contracts.isEmpty() && enabled) item("none") { QuietText("No agreements here yet.") }
        items(contracts, key = { it.id }) { agreement ->
            val other = if (actor == agreement.doerId) agreement.helperId else agreement.doerId
            AgreementRow(agreement, actor, names[other], agreement.id in state.pendingRevocations,
                !state.loading, { id, version ->
                    val live = runCatching { java.time.Instant.parse(agreement.expiresAt).isAfter(clock.now()) }
                        .getOrDefault(false)
                    if (live) model.accept(id, version) else model.refresh()
                }, model::decline, model::revoke) {
                model.resetChoices()
                helper = agreement.helperId
                replacing = agreement
                preview = null
                choosing = true
            }
        }
        item("offer") {
            if (!choosing) {
                if (suggestions.isEmpty()) QuietText("A second circle member is needed for an offer.")
                else MagneticButton("Choose a helper", { choosing = true }, Modifier.fillMaxWidth(), enabled)
            } else Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                SectionTitle(if (replacing == null) "New agreement" else "Replace agreement")
                if (replacing == null) suggestions.forEach { person ->
                    QuietAction(if (helper == person.principalId) "Selected · " + person.displayName
                        else "Choose " + person.displayName, enabled) {
                        model.resetChoices()
                        helper = person.principalId
                    }
                }
                val recipient = helper
                val prior = replacing
                if (recipient != null && recipient in names && (prior == null || prior in contracts)) {
                    Text("Helper · " + names.getValue(recipient), style = MaterialTheme.typography.titleLarge)
                    QuietText("Choose only the help you want. App activity sharing and app controls are unavailable.")
                    allowedSupportScopes.forEach { (id, label) ->
                        val selected = id in state.selectedScopes
                        Row(Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)
                            .toggleable(selected, enabled = enabled, role = Role.Checkbox) { model.toggleScope(id) },
                            verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(selected, onCheckedChange = null)
                            Text(label, Modifier.padding(start = RiseSpace.gap))
                        }
                    }
                    JournalField("Expires in days · 1 to 30", days, 2, true, enabled) { days = it }
                    val length = days.toIntOrNull() ?: 0
                    val expires = preview
                    if (expires == null) {
                        MagneticButton("Preview agreement", { preview = expiryFor(clock.now(), length) },
                            Modifier.fillMaxWidth(), enabled && state.selectedScopes.isNotEmpty() && length in 1..30)
                    } else {
                        val permissions = state.selectedScopes.sorted().joinToString { allowedSupportScopes.getValue(it) }
                        PageStatus(names.getValue(recipient) + " · $name\n$permissions\nEnds " +
                            localTimestamp(expires) + ". No automatic renewal.")
                        if (prior != null) QuietText("Sending ends version " + prior.version +
                            " immediately. The new version needs separate acceptance.")
                        MagneticButton(if (prior == null) "Send offer" else "Replace and send",
                            { model.offer(circleId, recipient, expires, prior) }, Modifier.fillMaxWidth(), enabled)
                    }
                }
                QuietAction("Cancel", !state.loading) {
                    helper = null
                    replacing = null
                    choosing = false
                    model.resetChoices()
                }
            }
        }
        if (state.error == null) item("refresh") { QuietAction("Refresh agreements", !state.loading, model::refresh) }
    }
}

@Composable
internal fun AgreementRow(
    agreement: ContractViewDto, actor: String, otherName: String?, pending: Boolean, enabled: Boolean,
    accept: (String, Long) -> Unit, decline: (String, Long) -> Unit, revoke: (String) -> Unit,
    replace: () -> Unit
) {
    val helper = actor == agreement.helperId
    val version = agreement.version
    val id = agreement.id
    val scopes = agreement.scopes.filterValues { it }.keys.sorted()
    Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
        SectionTitle(otherName ?: "Member unavailable")
        QuietText((if (helper) "You’re the helper" else "Your helper") +
            " · " + agreement.state + " · Version $version")
        Text(scopes.joinToString { allowedSupportScopes[it] ?: it.replace('_', ' ') })
        QuietText("Ends " + localTimestamp(agreement.expiresAt))
        if ("total" in scopes) QuietText("A shared total includes hidden app use. Hiding removes app details only.")
        if (!agreement.supported()) QuietText("This version includes unavailable permissions and cannot be accepted here.")
        when {
            pending -> QuietAction("Retry withdrawal", enabled) { revoke(id) }
            agreement.state in setOf("active", "pending") -> {
                QuietAction("Withdraw agreement", enabled) { revoke(id) }
                if (helper && agreement.state == "pending") {
                    QuietAction("Accept version $version", enabled && otherName != null && agreement.supported()) {
                        accept(id, version)
                    }
                    QuietAction("Decline version $version", enabled) { decline(id, version) }
                } else if (!helper && otherName != null) {
                    QuietAction("Change permissions", enabled, replace)
                }
            }
        }
        HorizontalDivider()
    }
}
