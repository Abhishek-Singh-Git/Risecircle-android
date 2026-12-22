package dev.risecircle.shell.feature.support

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import dev.risecircle.shell.core.network.MemberView
import dev.risecircle.shell.core.ui.JournalField
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.core.ui.localTimestamp
import dev.risecircle.shell.feature.consent.ConsentUiState
import dev.risecircle.shell.feature.consent.ContractViewDto
import dev.risecircle.shell.feature.consent.supported
import java.time.Instant

internal fun ContractViewDto.canNudge(actor: String, pending: Set<String>, now: Instant): Boolean =
    helperId == actor && doerId != actor && id !in pending && state == "active" &&
        version in 1L..Int.MAX_VALUE.toLong() && supported() && scopes["nudge"] == true &&
        runCatching { Instant.parse(expiresAt).isAfter(now) }.getOrDefault(false)

@Composable
internal fun SupportScreen(
    name: String, circleId: String, me: String, members: List<MemberView>,
    state: SupportUiState, consent: ConsentUiState, now: Instant,
    send: (String, String, Int) -> Unit, withdraw: (String) -> Unit,
    agreements: () -> Unit, partners: () -> Unit, refresh: () -> Unit, back: () -> Unit
) {
    val people = members.associate { it.principalId to it.displayName }
    val contracts = consent.contracts.filter {
        it.circleId == circleId && it.state == "active" && (it.doerId == me || it.helperId == me)
    }
    val messages = state.actions.filter { it.circleId == circleId && it.targetId == me }
    val busy = state.loading || consent.loading
    val error = consent.error ?: state.conflictOrQuotaMessage
    val ready = !busy && state.loaded && consent.error == null
    JournalPage("Support", name + " · Small, welcome gestures.", back) {
        loadNotice(busy, error, refresh, consent.notice ?: state.notice)
        if (consent.pendingRevocations.isNotEmpty()) item("pending") {
            PageStatus("Withdrawal pending. Access may continue until confirmed.", true)
        }
        item("choices") {
            PageLink("Agreements", agreements, "Review permissions or withdraw")
            PageLink("Daily partners", partners, "Offer your help or step back")
        }
        if (ready) item("limits") {
            SectionTitle("Personal nudges")
            QuietText("Across all circles today · " + state.remainingSendToday + " left to send, " +
                state.remainingReceiveToday + " left to receive. Quiet hours run from 10 pm to 8 am.")
            if (contracts.isEmpty()) QuietText("Start with an agreement. Support is always optional.")
        }
        items(contracts, key = { it.id }) { grant ->
            val other = if (me == grant.helperId) grant.doerId else grant.helperId
            val person = people[other]
            val pending = grant.id in consent.pendingRevocations
            Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                SectionTitle(person ?: "Member unavailable")
                QuietText("Version " + grant.version + " · Ends " + localTimestamp(grant.expiresAt))
                if (state.loaded && consent.error == null && person != null && grant.canNudge(me, consent.pendingRevocations, now)) {
                    var text by remember(grant.id, grant.version, state.sent) { mutableStateOf("") }
                    JournalField("A note for $person · 160 characters", text, 160, enabled = !busy) { text = it }
                    QuietAction("Send nudge to $person", !busy && text.isNotBlank() && state.remainingSendToday > 0) {
                        send(grant.id, text, grant.version.toInt())
                    }
                }
                QuietAction(if (pending) "Retry withdrawal" else "Withdraw agreement", !consent.loading) {
                    withdraw(grant.id)
                }
                HorizontalDivider()
            }
        }
        if (ready) {
            item("received") {
                SectionTitle("Received here")
                if (messages.isEmpty()) QuietText("No support notes yet.")
            }
            items(messages, key = { it.actionId }) { action ->
                Text(action.message)
                QuietText((action.senderId?.let { people[it] } ?: action.kind.replace('_', ' ')) +
                    " · " + localTimestamp(action.createdAt))
                HorizontalDivider()
            }
        }
        if (error == null) item("refresh") { QuietAction("Refresh support", !busy, refresh) }
    }
}
