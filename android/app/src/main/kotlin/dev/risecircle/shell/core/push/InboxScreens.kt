package dev.risecircle.shell.core.push

import android.Manifest
import android.app.NotificationManager
import android.content.Intent
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.ui.AnimatedStateHost
import dev.risecircle.shell.core.ui.FirstReveal
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PageTitle
import dev.risecircle.shell.core.ui.PageToolbar
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.localTimestamp

private fun categoryTitle(category: String) = when (category) {
    "membership" -> "Circle membership"
    "support" -> "Support"
    "challenges" -> "Challenges"
    "chat" -> "Chat"
    "rituals" -> "Rituals"
    else -> "Updates"
}

@Composable
internal fun InboxScreen(
    state: InboxUi,
    target: String?,
    onRefresh: () -> Unit,
    onMark: (String) -> Unit,
    onPreferences: () -> Unit,
    onChat: (String) -> Unit,
    onBack: () -> Unit
) {
    val page = state.result
    val rows = remember(page, target) {
        (page as? Outcome.Received)?.value?.currentItems().orEmpty().sortedBy { it.id != target }
    }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        PullToRefreshBox(isRefreshing = page == null, onRefresh = onRefresh, modifier = Modifier.safeDrawingPadding()) {
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(RiseSpace.margin),
                verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
                item("top") {
                    PageToolbar("Back", onBack) {
                        TextButton(onClick = onRefresh, enabled = page != null && state.marking == null) {
                            Text("Refresh")
                        }
                    }
                    PageTitle("Inbox", "Only you can see what you’ve read.")
                    PageLink("Notification preferences", onPreferences)
                }
                state.warning?.let { item("warning") { PageStatus(it, true) } }
                if (page is Outcome.Received && target != null && rows.none { it.id == target }) {
                    item("missing") { PageStatus("That update is no longer in your recent inbox.") }
                }
                if (rows.isEmpty()) {
                    item("status") {
                        AnimatedStateHost(page, { true }, "You’re all caught up. New updates will appear here.",
                            "Check for updates", onRefresh) {}
                    }
                }
                itemsIndexed(rows, key = { _, item -> item.id }) { index, row ->
                    FirstReveal(index) {
                        InboxRow(row, row.id == target, state.marking, onMark, onChat)
                    }
                }
                if (page is Outcome.Received && (page.value.nextCursor != null || rows.size >= 50)) {
                    item("limit") { Text("Showing up to 50 recent updates.") }
                }
            }
        }
    }
}

@Composable
private fun InboxRow(
    item: InboxItem, selected: Boolean, marking: String?,
    mark: (String) -> Unit, chat: (String) -> Unit
) {
    val colors = MaterialTheme.colorScheme
    val category = categoryTitle(item.category)
    val time = remember(item.createdAt) { localTimestamp(item.createdAt) }
    val unread = item.readAt == null
    Surface(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.medium,
        color = if (selected) colors.primaryContainer else colors.background,
        contentColor = if (selected) colors.onPrimaryContainer else colors.onBackground) {
        Column(Modifier.padding(if (selected) RiseSpace.inset else 0.dp),
            verticalArrangement = Arrangement.spacedBy(RiseSpace.unit)) {
            if (selected) Text("Opened from notification", style = MaterialTheme.typography.labelLarge)
            Column(Modifier.semantics(mergeDescendants = true) {}) {
                Text("$category · " + if (unread) "Unread" else "Read",
                    style = MaterialTheme.typography.titleMedium)
                Text(item.summary, style = MaterialTheme.typography.bodyLarge)
                Text(time, style = MaterialTheme.typography.bodyMedium)
            }
            if (item.category == "chat" && item.targetKind == "circle") {
                inboxId(item.targetId)?.let { circle ->
                    TextButton(onClick = { chat(circle) }, modifier = Modifier.semantics {
                        contentDescription = "Open chat for update from $time"
                    }) { Text("Open chat") }
                }
            }
            if (unread) {
                TextButton(onClick = { mark(item.id) }, enabled = marking == null,
                    modifier = Modifier.heightIn(min = RiseSpace.target).semantics {
                        contentDescription = "Mark $category update from $time as read"
                    }) { Text(if (marking == item.id) "Updating…" else "Mark as read") }
            }
        }
    }
    if (!selected) HorizontalDivider()
}

@Composable
internal fun PreferencesScreen(
    state: PreferencesUi,
    onLoad: () -> Unit,
    onChange: (NotificationPrefItem) -> Unit,
    onSave: () -> Unit,
    onBack: () -> Unit,
    deviceControls: @Composable () -> Unit
) {
    var confirmExit by remember { mutableStateOf(false) }
    val leave: () -> Unit = {
        if (state.edits != null && !state.saving) confirmExit = true else onBack()
    }
    BackHandler(enabled = state.edits != null && !state.saving, onBack = leave)
    if (confirmExit) {
        AlertDialog(
            onDismissRequest = { confirmExit = false },
            title = { Text("Discard changes?") },
            text = { Text("Your notification choices haven’t been confirmed.") },
            confirmButton = { TextButton(onClick = onBack) { Text("Discard changes") } },
            dismissButton = { TextButton(onClick = { confirmExit = false }) { Text("Keep editing") } }
        )
    }
    val result = state.result
    val choices = state.edits ?: (result as? Outcome.Received)?.value?.items.orEmpty()
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        LazyColumn(Modifier.fillMaxSize().safeDrawingPadding(), contentPadding = PaddingValues(RiseSpace.margin),
            verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
            item("heading") {
                PageToolbar("Back", leave)
                PageTitle("Notifications", "Choose which updates can reach your phone. Your inbox stays available.")
                Text("Quiet hours run from 10 pm to 8 am in your account time zone.",
                    Modifier.padding(top = RiseSpace.gap), style = MaterialTheme.typography.bodyMedium)
            }
            if (choices.isEmpty()) {
                item("status") {
                    AnimatedStateHost(result, { true }, "No categories available.", "Refresh", onLoad) {}
                }
            }
            items(choices, key = { it.category }) { choice ->
                val title = categoryTitle(choice.category)
                Column {
                    SectionTitle(title)
                    PreferenceSwitch("Push alerts", title, choice.pushEnabled, !state.saving) {
                        onChange(choice.copy(pushEnabled = it))
                    }
                    PreferenceSwitch("Quiet hours", title, choice.quietHoursEnabled,
                        choice.pushEnabled && !state.saving) {
                        onChange(choice.copy(quietHoursEnabled = it))
                    }
                    HorizontalDivider()
                }
            }
            if (choices.any { it.pushEnabled }) item("device") { deviceControls() }
            if (choices.isNotEmpty()) item("save") {
                Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                    if (state.saved) PageStatus("Notification choices saved.")
                    state.warning?.let { PageStatus(it, true) }
                    MagneticButton(if (state.saving) "Saving…" else "Save preferences",
                        onSave, Modifier.fillMaxWidth(), !state.saving && state.edits != null)
                }
            }
        }
    }
}

@Composable
private fun PreferenceSwitch(
    label: String, category: String, checked: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit
) {
    Row(Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)
        .toggleable(checked, enabled, role = Role.Switch, onValueChange = onChange)
        .semantics { contentDescription = "$category · $label" }
        .padding(vertical = RiseSpace.unit), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
        Text(label, Modifier.weight(1f).clearAndSetSemantics {}, color = if (enabled)
            MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
        Switch(checked = checked, onCheckedChange = null, enabled = enabled,
            modifier = Modifier.clearAndSetSemantics {})
    }
}

// Ask only on an explicit action. OS permission and server preferences are independent.
@Composable
internal fun DeviceNotificationControls() {
    val context = LocalContext.current
    val manager = remember(context) { context.getSystemService(NotificationManager::class.java) }
    fun allowed(): Boolean {
        val service = manager ?: return false
        return service.areNotificationsEnabled() &&
            service.getNotificationChannel(NotificationChannels.CHANNEL_VERIFIED_UPDATES)?.importance !=
                NotificationManager.IMPORTANCE_NONE
    }
    var enabled by remember { mutableStateOf(allowed()) }
    var requested by rememberSaveable { mutableStateOf(false) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        requested = true
        enabled = allowed()
    }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { enabled = allowed() }
    if (!enabled) {
        PageStatus("Android alerts are off on this device. You can still check your inbox.")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !requested &&
            manager?.areNotificationsEnabled() == false) {
            TextButton(onClick = { permission.launch(Manifest.permission.POST_NOTIFICATIONS) }) {
                Text("Allow Android notifications")
            }
        } else {
            TextButton(onClick = {
                context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                    .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName))
            }) { Text("Open Android settings") }
        }
    }
}
