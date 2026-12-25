package dev.risecircle.shell.feature.challenges

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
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
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.loadNotice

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
    modifier: Modifier = Modifier,
    // Standalone preview callers use the local "me" label. Navigation always supplies the session principal.
    actor: String = "me",
    refresh: () -> Unit = {},
    onProof: (String, Boolean) -> Unit = { _, _ -> },
    onAppeal: (String) -> Unit = {},
    onRule: (String, Int) -> Unit = { _, _ -> },
    safetyMessage: String? = null,
    hidden: Set<String> = emptySet()
) {
    val list = rememberLazyListState()
    var creating by remember { mutableStateOf(false) }
    LaunchedEffect(creating, state.error, state.statusBanner) { list.scrollToItem(0) }
    var hours by remember { mutableStateOf(state.draftHoursAhead.toString()) }
    var target by remember { mutableStateOf(state.draftLogTarget.toString()) }
    var choices by remember(state.challenges) { mutableStateOf(emptyMap<String, String>()) }
    var confirmBlock by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(state.statusBanner) { if (state.statusBanner != null) creating = false }
    val rows = state.challenges.filter { it.circleId == circleId }.flatMap { it.attempts }
        .filter { it.circleId == circleId && it.otherParty(actor)?.let { id -> id !in hidden } == true }
    JournalPage("Challenges", null, onBack, modifier, list = list) {
        loadNotice(state.loading, state.error, refresh, state.statusBanner)
        if (state.loading || state.error != null) return@JournalPage
        if (safetyMessage != null) item { PageStatus(safetyMessage) }
        if (creating) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                    SectionTitle("Invite friends")
                    QuietText("Each friend can win. You’ll review proof. Terms lock when sent.")
                    JournalField("Conditions", state.draftConditions, 500) { onUpdateDraft(it, null, null, null) }
                    JournalField("Optional nonfinancial stakes", state.draftStakes, 140) { onUpdateDraft(null, it, null, null) }
                    JournalField("Hours from now · 1 to 720", hours, 3, true) {
                        hours = it
                        onUpdateDraft(null, null, it.toIntOrNull(), null)
                    }
                    val logs = state.draftMode == "log_rule"
                    QuietAction(if (logs) "Daily logs · Switch to proof" else "Manual proof · Switch to logs") {
                        onUpdateDraft(null, null, null, if (logs) "manual_proof" else "log_rule")
                    }
                    if (logs) {
                        QuietText("Include the target and unit in your conditions. Your friends’ logs stay private.")
                        QuietAction("Unit · ${state.draftLogUnit}. Change unit") {
                            onRule(if (state.draftLogUnit == "count") "minutes" else "count", state.draftLogTarget)
                        }
                        JournalField("Daily amount · 1 to 10,000", target, 5, true) {
                            target = it
                            it.toIntOrNull()?.let { amount -> onRule(state.draftLogUnit, amount) }
                        }
                    }
                    SectionTitle("Who’s invited?")
                }
            }
            val members = availableMembers.filter { it.first != actor && it.first !in hidden }
            if (members.isEmpty()) item { QuietText("Invite a friend to this circle first.") }
            items(members, key = { it.first }) { (id, name) ->
                val chosen = id in state.selectedParticipantIds
                QuietAction(if (chosen) "Remove $name" else "Invite $name", chosen || state.selectedParticipantIds.size < 20) {
                    onToggleParticipant(id)
                }
            }
            item {
                MagneticButton("Send challenge", { onCreateChallenge(circleId) }, Modifier.fillMaxWidth(),
                    state.draftConditions.isNotBlank() && (hours.toIntOrNull() ?: 0) in 1..720 &&
                        (state.draftMode != "log_rule" || (target.toIntOrNull() ?: 0) in 1..10000) &&
                        state.selectedParticipantIds.isNotEmpty() &&
                        state.selectedParticipantIds.all { id -> members.any { it.first == id } })
                QuietAction("Back to attempts") { creating = false }
            }
            return@JournalPage
        }
        if (rows.isEmpty()) item { QuietText("Start a challenge with someone in this circle.") }
        for (bucket in AttemptBucket.entries) {
            val group = rows.filter { it.bucket() == bucket }
            if (group.isEmpty()) continue
            val label = when (bucket) {
                AttemptBucket.PENDING -> "Pending Invitations"
                AttemptBucket.ACTIVE -> "In progress"
                AttemptBucket.RESOLVED -> "Results"
            }
            item { SectionTitle("$label (${group.size})") }
            items(group, key = { it.attemptId }) { a ->
                val other = a.otherParty(actor) ?: return@items
                val participant = a.participantId == actor
                val name = state.people[other] ?: "Circle member"
                val seconds = remainingSecondsProvider(a.deadline)
                val id = a.attemptId
                Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                    Text(a.conditions, style = MaterialTheme.typography.titleMedium)
                    if (a.acceptsUnit(a.requiredUnit)) QuietText("Target: ${a.targetAmount} ${a.requiredUnit}")
                    val role = if (participant) "Reviewer" else "Participant"
                    QuietText("$role · $name · ${a.state.replace('_', ' ')}")
                    a.stakes?.let { QuietText("Stakes · $it") }
                    if (a.state == "invited" || a.state == "accepted") {
                        QuietText(if (seconds > 0) "Due ${a.deadline} · ${(seconds + 59) / 60} min left"
                            else "Deadline reached. Refresh for the result.")
                    }
                    if (participant && a.state == "invited" && seconds > 0) {
                        val logs = a.mode == "log_rule"
                        val compatible = availableGoals.filter { a.acceptsUnit(state.goalUnits[it.first]) }
                        val selected = choices[id]?.takeIf { key -> compatible.any { it.first == key } }
                        if (logs) {
                            when {
                                !a.acceptsUnit(a.requiredUnit) -> QuietText("Target unavailable. Refresh before accepting.")
                                state.goalIssue != null -> PageStatus(state.goalIssue, true)
                                compatible.isEmpty() -> QuietText("Add a goal in ${a.requiredUnit} in Today, then refresh.")
                                else -> QuietText("Choose a private goal in ${a.requiredUnit}.")
                            }
                            compatible.forEach { (key, title) ->
                                QuietAction(if (choices[id] == key) "Selected · $title" else "Choose $title") {
                                    choices = choices + (id to key)
                                }
                            }
                        }
                        QuietAction("Accept", !logs || selected != null) {
                            onSelectGoal(selected)
                            onDecideAttempt(id, "accept", a.deadline)
                        }
                        QuietAction("Decline permanently") { onDecideAttempt(id, "decline", a.deadline) }
                    }
                    if (a.mode == "manual_proof") {
                        if (participant && a.state == "accepted" && seconds > 0)
                            QuietAction("Choose proof") { onProof(id, false) }
                        if (!participant && a.state == "waiting_review")
                            QuietAction("Review proof") { onProof(id, true) }
                        if (a.state == "waiting_review") QuietText("Review lasts 12 hours from submission. No decision earns an unreviewed pass.")
                    } else if (a.state == "accepted") QuietText("Only eligible logs from one day count after acceptance. Each log counts once.")
                    if (a.canAppeal()) QuietAction("Appeal or check status") { onAppeal(id) }
                    if (other in state.people) {
                        QuietAction("Reporting options for $name") { onReportParty(other) }
                        if (confirmBlock == id) {
                            QuietAction("Confirm block of $name") { confirmBlock = null; onBlockParty(other) }
                            QuietAction("Cancel block") { confirmBlock = null }
                        } else QuietAction("Block $name") { confirmBlock = id }
                    }
                    HorizontalDivider()
                }
            }
        }
        item { PrimaryAction("Create challenge") { creating = true } }
        item { QuietAction("Refresh", action = refresh) }
    }
}

internal fun AttemptViewDto.canAppeal() = state in setOf("passed", "unreviewed_pass", "failed")
