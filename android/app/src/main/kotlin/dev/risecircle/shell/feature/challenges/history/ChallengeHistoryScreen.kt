package dev.risecircle.shell.feature.challenges.history

import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.feature.challenges.AttemptViewDto
import dev.risecircle.shell.feature.challenges.canAppeal

fun displayPartyName(rawName: String?): String = rawName?.takeIf { it.isNotBlank() } ?: "[Deleted User]"

internal fun participantLabel(a: AttemptViewDto, names: Map<String, String?>): String {
    val key = "${a.circleId}/${a.participantId}"
    return when {
        key in names -> names[key]?.takeIf { it.isNotBlank() } ?: "Name unavailable"
        a.participantId in names -> displayPartyName(names[a.participantId])
        else -> "Name unavailable"
    }
}

@Composable
fun ChallengeHistoryScreen(
    items: List<AttemptViewDto>, partyNames: Map<String, String?>,
    onOpenAppeal: (attemptId: String) -> Unit, onBack: () -> Unit,
    modifier: Modifier = Modifier, loading: Boolean = false, error: String? = null, refresh: () -> Unit = {}
) {
    JournalPage("Challenge History", "Archived results · Recent decisions stay in your circle until cleanup.", onBack, modifier) {
        loadNotice(loading, error, refresh)
        if (loading || error != null) return@JournalPage
        if (items.isEmpty()) item { QuietText("No archived results yet.") }
        items(items, key = { it.attemptId }) { a ->
            Text(a.conditions, style = MaterialTheme.typography.titleMedium)
            QuietText("Participant: ${participantLabel(a, partyNames)} | Status: ${a.state.replace('_', ' ')}")
            if (a.canAppeal()) QuietAction("Open Appeal / View Status") { onOpenAppeal(a.attemptId) }
            HorizontalDivider()
        }
        item { QuietAction("Refresh", action = refresh) }
    }
}
