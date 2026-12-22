package dev.risecircle.shell.feature.rituals

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import dev.risecircle.shell.feature.challenges.RitualProposal
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId

@Composable
fun RitualsScreen(
    state: RitualsUiState, onRefresh: () -> Unit, onDecide: (String, String) -> Unit,
    onCancel: (String) -> Unit, onCheckIn: (String) -> Unit, onBack: () -> Unit,
    actor: String = "", now: Instant = Instant.EPOCH
) {
    var confirm by remember(state.rituals) { mutableStateOf<String?>(null) }
    val mine = state.rituals.filter { r -> r.members.any { it.principalId == actor } }
    JournalPage("Shared rituals", "A little time together. No points, proof or device controls.", onBack, brand = true) {
        loadNotice(state.loading, state.error, onRefresh, state.notice)
        if (state.loading || state.error != null) return@JournalPage
        if (mine.isEmpty()) item { QuietText("Plan a ritual from a circle or wait for an invitation.") }
        mine.forEach { r ->
            val member = r.members.first { it.principalId == actor }
            val active = r.status == "active"
            val organizer = actor == r.organizerId
            item(r.ritualId) {
                SectionTitle(r.title)
                QuietText("${r.durationMinutes} minutes · ${r.recurrence} · ${if (active) member.status else r.status}")
                if (active && member.status == "invited" && !organizer) {
                    QuietAction("Join ${r.title}") { onDecide(r.ritualId, "accept") }
                    QuietAction("Decline ${r.title}") { onDecide(r.ritualId, "decline") }
                }
            }
            items(r.occurrences, key = { it.occurrenceId }) { occurrence ->
                Text(formatRitualWindow(occurrence.startsAt, r.organizerZone))
                QuietText("${occurrence.checkedInCount} checked in · ${occurrence.status}")
                if (occurrence.myCheckedIn) QuietText("You checked in")
                else if (active && member.status == "accepted" && occurrence.canCheckIn(now))
                    QuietAction("Check in to ${r.title}") { onCheckIn(occurrence.occurrenceId) }
            }
            item("end-${r.ritualId}") {
                if (active && member.status == "accepted") {
                    val action = if (organizer) "Cancel series" else "Withdraw from future dates"
                    if (confirm == r.ritualId) {
                        QuietAction("Confirm · $action") {
                            if (organizer) onCancel(r.ritualId) else onDecide(r.ritualId, "withdraw")
                        }
                        QuietAction("Keep my plans") { confirm = null }
                    } else QuietAction(action) { confirm = r.ritualId }
                }
                HorizontalDivider()
            }
        }
        item { QuietAction("Refresh", action = onRefresh) }
    }
}

internal fun validStart(input: String, zone: String, now: Instant): Boolean = runCatching {
    val local = LocalDateTime.parse(input.replace(' ', 'T'))
    val tz = ZoneId.of(zone)
    val start = local.atZone(tz).withEarlierOffsetAtOverlap().toInstant()
    tz.rules.getValidOffsets(local).isNotEmpty() && start > now && start <= now.plusSeconds(30L * 86400)
}.getOrDefault(false)

@Composable
internal fun PlanRitual(circle: String, members: Map<String, String>, zone: String, now: Instant,
    state: RitualsUiState, send: (RitualProposal) -> Unit, back: () -> Unit, open: () -> Unit) {
    var title by remember { mutableStateOf("") }
    var start by remember { mutableStateOf("") }
    var minutes by remember { mutableStateOf("30") }
    var count by remember { mutableStateOf("1") }
    var guests by remember { mutableStateOf(emptySet<String>()) }
    val valid = remember(start, zone, now) { validStart(start, zone, now) }
    JournalPage("Plan a ritual", "$circle · $zone", back) {
        if (state.notice != null) {
            item { PageStatus(state.notice); PrimaryAction("See rituals", open) }
            return@JournalPage
        }
        if (state.loading) { item { PageStatus("Sending invitations…") }; return@JournalPage }
        if (state.error != null) {
            item { PageStatus(state.error, true); QuietAction("Check rituals", action = open) }
            return@JournalPage
        }
        item {
            Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                JournalField("Title", title, 80) { title = it }
                QuietText("Start in the next 30 days. Use YYYY-MM-DD HH:MM in $zone.")
                JournalField("Local start", start, 16) { start = it }
                if (start.length == 16 && !valid) QuietText("Choose a valid upcoming date and time.")
                JournalField("Minutes · 5 to 240", minutes, 3, true) { minutes = it }
                JournalField("Occurrences · 1 to 8", count, 1, true) { count = it }
                QuietText("One date or weekly. Clock changes skip missing times and use the earlier repeated time.")
                SectionTitle("Invite friends")
                if (members.isEmpty()) QuietText("You need another member to plan a ritual.")
            }
        }
        items(members.keys.toList(), key = { it }) { id ->
            val selected = id in guests
            QuietAction((if (selected) "Remove " else "Invite ") + members[id], selected || guests.size < 20) {
                guests = if (selected) guests - id else guests + id
            }
        }
        item {
            MagneticButton("Send invitations", {
                send(RitualProposal(title.trim(), guests.toList(), zone, start.replace(' ', 'T'), minutes.toInt(),
                    if (count == "1") "once" else "weekly", count.toInt()))
            }, Modifier.fillMaxWidth(), guests.isNotEmpty() && members.keys.containsAll(guests) &&
                title.isNotBlank() && valid && (minutes.toIntOrNull() ?: 0) in 5..240 && (count.toIntOrNull() ?: 0) in 1..8)
        }
    }
}
