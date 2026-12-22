package dev.risecircle.shell.feature.safety

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import dev.risecircle.shell.core.ui.LoadingRows
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PageTitle
import dev.risecircle.shell.core.ui.PageToolbar
import dev.risecircle.shell.core.ui.RiseSpace

@Composable
fun BlockedListScreen(
    state: SafetyUiState,
    onRefresh: () -> Unit,
    onUnblock: (String) -> Unit,
    onBack: () -> Unit
) {
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { onRefresh() }
    var selection by remember(state.blocks) { mutableStateOf<String?>(null) }
    selection?.let { id ->
        AlertDialog(
            onDismissRequest = { selection = null },
            title = { Text("Unblock this account?") },
            text = { Text("Contact will be possible again. Previous support permissions stay off.\n\n$id",
                Modifier.verticalScroll(rememberScrollState())) },
            confirmButton = {
                Button(onClick = { selection = null; onUnblock(id) }) { Text("Unblock") }
            },
            dismissButton = { TextButton(onClick = { selection = null }) { Text("Cancel") } }
        )
    }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        LazyColumn(Modifier.fillMaxSize().safeDrawingPadding(), contentPadding = PaddingValues(RiseSpace.margin),
            verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
            item {
                PageToolbar("Back", onBack) {
                    TextButton(onClick = onRefresh, enabled = !state.busy) { Text("Refresh") }
                }
                PageTitle("Blocked people", "Blocking stops contact. Names are hidden here for privacy.")
            }
            if (state.busy) item { LoadingRows() }
            state.error?.let { item { PageStatus(it, true) } }
            state.notice?.let { item { PageStatus(it) } }
            if (state.blocks.isEmpty() && !state.busy && state.error == null) {
                item { Text("No blocked accounts.") }
            }
            items(state.blocks, key = { it.blockedPrincipalId }) { account ->
                val id = account.blockedPrincipalId
                Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                    Text("Blocked on ${account.updatedAt.take(10)} UTC", style = MaterialTheme.typography.titleMedium)
                    Text("Account reference $id", style = MaterialTheme.typography.bodyMedium)
                    OutlinedButton(onClick = { selection = id }, enabled = !state.busy,
                        modifier = Modifier.heightIn(min = RiseSpace.target).semantics {
                            contentDescription = "Unblock account ending in ${id.takeLast(6)}"
                        }) { Text("Unblock") }
                    HorizontalDivider()
                }
            }
        }
    }
}

@Composable
fun ReportDialog(
    targetLabel: String,
    onDismiss: () -> Unit,
    onSubmit: (String) -> Unit
) {
    var reason by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Report $targetLabel") },
        text = {
            OutlinedTextField(
                value = reason,
                onValueChange = { if (it.length <= 500) reason = it },
                label = { Text("Reason") }, maxLines = 4,
                supportingText = { Text("${reason.length} of 500 characters") },
                modifier = Modifier.fillMaxWidth()
            )
        },
        confirmButton = {
            Button(
                onClick = { onSubmit(reason) },
                enabled = reason.isNotBlank()
            ) {
                Text("Submit report")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        }
    )
}
