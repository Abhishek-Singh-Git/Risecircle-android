package dev.risecircle.shell.feature.circles

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import dev.risecircle.shell.R
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LifecycleResumeEffect
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.feature.safety.ReportDialog
import dev.risecircle.shell.feature.safety.SafetyUiState

@Composable
fun CirclesHubScreen(
    state: CirclesUiState,
    onRefresh: () -> Unit,
    onCreateName: (String) -> Unit,
    onCreateCapacity: (Int) -> Unit,
    onCreateSecret: (String) -> Unit,
    onCreateSubmit: () -> Unit,
    onJoinName: (String) -> Unit,
    onJoinSecret: (String) -> Unit,
    onJoinSubmit: () -> Unit,
    onWithdrawRequest: (String) -> Unit,
    onAcceptTransfer: (String) -> Unit,
    onOpenCircle: (String) -> Unit,
    onOpenBlocked: () -> Unit,
    onBack: () -> Unit,
    onOpenRituals: (() -> Unit)? = null
) {
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { onRefresh() }

    Scaffold { padding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 24.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            item {
                Text(
                    "Circles",
                    style = MaterialTheme.typography.headlineMedium,
                    modifier = Modifier.semantics { heading() }
                )
            }
            if (onOpenRituals != null) {
                item(key = "shared_rituals") {
                    TextButton(onClick = onOpenRituals, modifier = Modifier.heightIn(min = 48.dp)) {
                        Text(stringResource(R.string.open_rituals))
                    }
                }
            }
            if (state.busy) {
                item { LinearProgressIndicator(Modifier.fillMaxWidth()) }
            }
            state.error?.let { err ->
                item { Text(err, color = MaterialTheme.colorScheme.error) }
            }
            state.notice?.let { msg ->
                item { Text(msg, color = MaterialTheme.colorScheme.primary) }
            }

            if (state.conflictReloadNeeded && !state.busy) {
                item { PrimaryAction("Reload circles", onRefresh) }
            }
            if (state.myTransfers.isNotEmpty()) {
                item {
                    Text(
                        "Pending leadership offers",
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.semantics { heading() }
                    )
                }
                items(state.myTransfers, key = { it.id }) { offer ->
                    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
                        Text("Circle ${offer.circleId}", style = MaterialTheme.typography.bodyMedium)
                        Spacer(Modifier.height(6.dp))
                        Button(
                            enabled = !state.busy,
                            onClick = { onAcceptTransfer(offer.id) },
                            modifier = Modifier.heightIn(min = 48.dp)
                        ) {
                            Text("Accept leadership")
                        }
                        HorizontalDivider(Modifier.padding(top = 8.dp))
                    }
                }
            }

            if (state.myJoinRequests.isNotEmpty()) {
                item {
                    Text(
                        "Pending join requests",
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.semantics { heading() }
                    )
                }
                items(state.myJoinRequests, key = { it.id }) { req ->
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text("Circle ${req.circleId.take(8)} (${req.status})")
                        TextButton(
                            enabled = !state.busy,
                            onClick = { onWithdrawRequest(req.id) },
                            modifier = Modifier.heightIn(min = 48.dp)
                        ) {
                            Text("Withdraw")
                        }
                    }
                }
            }

            item {
                Text(
                    "Your circles",
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.semantics { heading() }
                )
            }
            if (state.circles.isEmpty() && !state.busy) {
                item { Text("No active circles yet.") }
            } else {
                items(state.circles, key = { it.id }) { circle ->
                    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
                        Text(
                            "${circle.name} (${circle.memberCount}/${circle.capacity} · ${circle.role})",
                            style = MaterialTheme.typography.bodyMedium
                        )
                        Spacer(Modifier.height(6.dp))
                        OutlinedButton(
                            onClick = { onOpenCircle(circle.id) },
                            modifier = Modifier.heightIn(min = 48.dp)
                        ) {
                            Text("Open circle")
                        }
                        HorizontalDivider(Modifier.padding(top = 8.dp))
                    }
                }
            }

            item {
                Text(
                    "Create a circle",
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.semantics { heading() }
                )
                OutlinedTextField(
                    value = state.createName,
                    onValueChange = onCreateName,
                    label = { Text("Circle name (3-48 chars)") },
                    modifier = Modifier.fillMaxWidth()
                )
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = state.createCapacity.toString(),
                    onValueChange = { raw -> raw.toIntOrNull()?.let(onCreateCapacity) },
                    label = { Text("Capacity (2-20)") },
                    modifier = Modifier.fillMaxWidth()
                )
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = state.createSecret,
                    onValueChange = onCreateSecret,
                    label = { Text("Invitation secret (12-128 chars)") },
                    visualTransformation = PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth()
                )
                Spacer(Modifier.height(8.dp))
                Button(
                    onClick = onCreateSubmit,
                    enabled = !state.busy,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp),
                    shape = MaterialTheme.shapes.medium
                ) { Text("Create circle") }
            }

            item {
                Text(
                    "Request to join",
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.semantics { heading() }
                )
                OutlinedTextField(
                    value = state.joinName,
                    onValueChange = onJoinName,
                    label = { Text("Circle name") },
                    modifier = Modifier.fillMaxWidth().testTag("joinName")
                )
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = state.joinSecret,
                    onValueChange = onJoinSecret,
                    label = { Text("Invitation secret") },
                    visualTransformation = PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth().testTag("joinSecret")
                )
                Spacer(Modifier.height(8.dp))
                OutlinedButton(
                    enabled = !state.busy,
                    onClick = onJoinSubmit,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                ) {
                    Text("Send join request")
                }
            }

            item {
                OutlinedButton(
                    onClick = onOpenBlocked,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                ) {
                    Text("Blocked people")
                }
                Spacer(Modifier.height(8.dp))
                OutlinedButton(
                    onClick = onBack,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                ) {
                    Text("Back to profile")
                }
            }
        }
    }
}

@Composable
fun CircleDetailScreen(
    circleId: String,
    state: CirclesUiState,
    safetyState: SafetyUiState,
    onLoad: (String) -> Unit,
    onDecideRequest: (String, String, String) -> Unit,
    onRotateInput: (String) -> Unit,
    onRotateSubmit: (String) -> Unit,
    onRemoveMember: (String, String) -> Unit,
    onOfferTransfer: (String, String) -> Unit,
    onLeave: (String) -> Unit,
    onDisband: (String) -> Unit,
    onReport: (String, String, String) -> Unit,
    onBlock: (String) -> Unit,
    onOpenRankings: () -> Unit = {},
    onPauseDetail: () -> Unit = {},
    onBack: () -> Unit
) {
    LifecycleResumeEffect(circleId) {
        onLoad(circleId)
        onPauseOrDispose { onPauseDetail() }
    }
    LaunchedEffect(state.membershipLost) {
        if (state.membershipLost) onBack()
    }

    val circle = state.activeCircle?.takeIf { it.id == circleId && !state.membershipLost }
    var reportTarget by remember(circle) { mutableStateOf<Pair<String, String>?>(null) }
    var confirmAction by remember(circle) { mutableStateOf<Pair<String, () -> Unit>?>(null) }

    reportTarget?.let { (kind, targetId) ->
        ReportDialog(
            targetLabel = kind,
            onDismiss = { reportTarget = null },
            onSubmit = { reason ->
                onReport(kind, targetId, reason)
                reportTarget = null
            }
        )
    }

    confirmAction?.let { (title, action) ->
        AlertDialog(
            onDismissRequest = { confirmAction = null },
            title = { Text(title) },
            text = { Text("This action cannot be undone.") },
            confirmButton = {
                Button(enabled = !state.busy, onClick = {
                    confirmAction = null
                    action()
                }) { Text("Confirm") }
            },
            dismissButton = {
                TextButton(onClick = { confirmAction = null }) { Text("Cancel") }
            }
        )
    }

    val isFull = circle != null && circle.memberCount >= circle.capacity

    Scaffold { padding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 24.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            item {
                Text(
                    circle?.name ?: "Circle",
                    style = MaterialTheme.typography.headlineMedium,
                    modifier = Modifier.semantics { heading() }
                )
                if (circle != null) {
                    Text(
                        "${circle.memberCount}/${circle.capacity} members · gen ${circle.inviteGeneration} · ${circle.role}",
                        style = MaterialTheme.typography.bodyMedium
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedButton(onClick = onOpenRankings) {
                        Text("Rankings & Badges")
                    }
                }
            }
            if (state.busy) {
                item { LinearProgressIndicator(Modifier.fillMaxWidth()) }
            }
            if (state.conflictReloadNeeded && !state.busy) {
                item {
                    PrimaryAction("Reload circle state") { onLoad(circleId) }
                }
            }
            state.error?.let { err ->
                item { Text(err, color = MaterialTheme.colorScheme.error) }
            }
            state.notice?.let { msg ->
                item { Text(msg, color = MaterialTheme.colorScheme.primary) }
            }

            if (circle?.role == "leader" && state.circleRequests.isNotEmpty()) {
                item {
                    Text(
                        "Pending requests",
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.semantics { heading() }
                    )
                }
                items(state.circleRequests, key = { it.id }) { req ->
                    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
                        Text(req.displayName, style = MaterialTheme.typography.bodyMedium)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(
                                onClick = { onDecideRequest(circleId, req.id, "accept") },
                                enabled = !isFull && !state.busy,
                                modifier = Modifier.heightIn(min = 48.dp)
                            ) {
                                Text(if (isFull) "Full" else "Accept")
                            }
                            OutlinedButton(
                                enabled = !state.busy,
                                onClick = { onDecideRequest(circleId, req.id, "reject") },
                                modifier = Modifier.heightIn(min = 48.dp)
                            ) {
                                Text("Reject")
                            }
                        }
                    }
                }
            }

            item {
                Text(
                    "Members",
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.semantics { heading() }
                )
            }
            val visibleMembers = if (circle == null) emptyList() else {
                state.members.filterNot { it.principalId in safetyState.hiddenTargets }
            }
            items(visibleMembers, key = { it.principalId }) { member ->
                Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
                    Text("${member.displayName} (${member.role})", style = MaterialTheme.typography.bodyMedium)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        TextButton(
                            onClick = { reportTarget = "circle" to circleId },
                            modifier = Modifier.heightIn(min = 48.dp)
                        ) { Text("Report") }
                        if (member.principalId != circle?.leaderId || circle.role != "leader") {
                            TextButton(
                                onClick = {
                                    confirmAction = "Block ${member.displayName}?" to {
                                        onBlock(member.principalId)
                                    }
                                },
                                modifier = Modifier.heightIn(min = 48.dp)
                            ) { Text("Block") }
                        }
                        if (circle?.role == "leader" && member.role != "leader") {
                            TextButton(
                                onClick = {
                                    confirmAction = "Transfer leadership to ${member.displayName}?" to {
                                        onOfferTransfer(circleId, member.principalId)
                                    }
                                },
                                modifier = Modifier.heightIn(min = 48.dp)
                            ) { Text("Transfer") }
                            TextButton(
                                onClick = {
                                    confirmAction = "Remove ${member.displayName}?" to {
                                        onRemoveMember(circleId, member.principalId)
                                    }
                                },
                                modifier = Modifier.heightIn(min = 48.dp)
                            ) { Text("Remove") }
                        }
                    }
                    HorizontalDivider(Modifier.padding(top = 6.dp))
                }
            }

            if (circle?.role == "leader") {
                item {
                    OutlinedTextField(
                        value = state.rotateSecretInput,
                        onValueChange = onRotateInput,
                        label = { Text("New invitation secret (12-128 chars)") },
                        visualTransformation = PasswordVisualTransformation(),
                        modifier = Modifier.fillMaxWidth()
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedButton(
                        onClick = {
                            confirmAction = "Rotate invitation secret and cancel open requests?" to {
                                onRotateSubmit(circleId)
                            }
                        },
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                    ) { Text("Rotate secret") }
                    Spacer(Modifier.height(8.dp))
                    OutlinedButton(
                        onClick = {
                            confirmAction = "Disband ${circle.name}?" to { onDisband(circleId) }
                        },
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                    ) { Text("Disband circle") }
                }
            } else if (circle != null) {
                item {
                    OutlinedButton(
                        onClick = {
                            confirmAction = "Leave ${circle.name}?" to { onLeave(circleId) }
                        },
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                    ) { Text("Leave circle") }
                }
            }

            item {
                OutlinedButton(
                    onClick = onBack,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                ) { Text("Back") }
            }
        }
    }
}
