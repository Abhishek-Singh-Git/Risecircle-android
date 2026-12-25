package dev.risecircle.shell.feature.wellbeing

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.risecircle.shell.core.ui.JournalField
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.loadNotice
import dev.risecircle.shell.core.ui.localTimestamp
import dev.risecircle.shell.core.usage.UsageCoverage
import java.time.Instant

@Composable
fun WellbeingScreen(
    state: WellbeingUiState, onOpenSettings: () -> Unit, onRefresh: () -> Unit,
    modifier: Modifier = Modifier,
    back: (() -> Unit)? = null, recovery: (() -> Unit)? = null, controls: (() -> Unit)? = null,
    dismiss: () -> Unit = {}, saveThreshold: (Int) -> Unit = {}
) {
    val sample = state.snapshot
    JournalPage("Screen time", "Private to this Android device.", back, modifier) {
        loadNotice(state.loading, state.issue, onRefresh)
        item("privacy") {
            Text("Usage Access lets RiseCircle measure unlocked time in foreground apps, including work and study. " +
                "Overlapping apps count once. Raw activity stays on this device.")
            QuietText("Android can refresh this summary in the background. Local summaries expire after 48 hours. " +
                "You can turn access off in Android settings. No friend receives this summary.")
        }
        if (!state.loading && state.hasUsageAccess) {
            item("today") {
                SectionTitle("Observed today")
                Text(sample.summary(), style = MaterialTheme.typography.headlineLarge)
                QuietText(when (sample?.coverage) {
                    UsageCoverage.COMPLETE -> "Measured time"
                    UsageCoverage.PARTIAL -> "Partial coverage. Missing time is unknown."
                    else -> "No reliable measurement yet."
                })
                if (sample != null) {
                    QuietText("As of " + formatEvent(sample.asOfMs))
                    if (sample.isStale) PageStatus("Over 30 minutes old. Refresh before relying on this.", true)
                    SectionTitle("Android events")
                    QuietText("These are device signals. They don’t prove anyone is online.")
                    val lastApp = sample.lastForegroundAppLabel ?: sample.lastForegroundPackage
                    Text("Last used app · " + (lastApp ?: "Unknown") + " · " + formatEvent(sample.lastForegroundMs))
                    val lastActiveMs = listOfNotNull(
                        sample.lastForegroundMs,
                        sample.lastKeyguardHiddenMs,
                        sample.lastScreenInteractiveMs
                    ).maxOrNull()
                    Text("Last phone active · " + formatEvent(lastActiveMs))
                    Text("Last foreground app event · " + formatEvent(sample.lastForegroundMs))
                    Text("Lock screen hidden · " + formatEvent(sample.lastKeyguardHiddenMs))
                    Text("Screen interactive · " + formatEvent(sample.lastScreenInteractiveMs))
                }
                QuietAction("Refresh screen time", action = onRefresh)
            }
            if (state.offer && recovery != null) item("offer") {
                PageStatus("You reached your screen time threshold. Ready for a pause?")
                PrimaryAction("Choose a break", recovery)
                QuietAction("Not now", action = dismiss)
            }
            item("threshold") {
                var input by remember(state.threshold) { mutableStateOf(state.threshold.toString()) }
                SectionTitle("A gentle reminder")
                QuietText("At most once a day here. Currently " + state.threshold + " minutes.")
                JournalField("Threshold · 15 to 720 minutes", input, 3, true) { input = it }
                val minutes = input.toIntOrNull() ?: 0
                QuietAction("Save threshold", minutes in 15..720 && minutes != state.threshold) { saveThreshold(minutes) }
            }
        } else if (!state.loading) item("access") {
            PageStatus("Screen time is unknown while Usage Access is off.")
            QuietAction("Check access again", action = onRefresh)
        }
        item("settings") {
            PageLink("Open Android Usage Access", onOpenSettings)
            if (controls != null) PageLink("Budgets & hidden apps", controls, "Review what is sent before saving")
            if (recovery != null) PageLink("Breathing & focus", recovery)
        }
    }
}

private fun formatEvent(time: Long?) = time?.let { localTimestamp(Instant.ofEpochMilli(it).toString()) } ?: "Unknown"
