package dev.risecircle.shell.feature.circles

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LifecycleResumeEffect
import dev.risecircle.shell.R
import dev.risecircle.shell.core.ui.ExpandableCard
import dev.risecircle.shell.core.ui.FirstReveal
import dev.risecircle.shell.core.ui.Landscape
import dev.risecircle.shell.core.ui.LoadingRows
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PageTitle
import dev.risecircle.shell.core.ui.PersonInitial
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.feature.safety.ReportDialog
import dev.risecircle.shell.feature.safety.SafetyUiState

private fun String.fits(range: IntRange) = codePointCount(0, length) in range

@Composable
private fun InvitationInput(value: String, onChange: (String) -> Unit, tag: String, label: String) {
    OutlinedTextField(
        value = value, onValueChange = onChange,
        label = { Text(label) }, singleLine = true,
        supportingText = { Text("12–128 characters. Keep it private.") },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
        visualTransformation = PasswordVisualTransformation(),
        shape = MaterialTheme.shapes.medium, modifier = Modifier.fillMaxWidth().testTag(tag)
    )
}

@Composable
private fun CircleAction(label: String, context: String, enabled: Boolean, onClick: () -> Unit) {
    TextButton(onClick = onClick, enabled = enabled,
        modifier = Modifier.heightIn(min = RiseSpace.target).semantics {
            contentDescription = "$label · $context"
        }) { Text(label) }
}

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
    onOpenRituals: (() -> Unit)? = null,
    onInbox: (() -> Unit)? = null
) {
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { onRefresh() }

    var creating by rememberSaveable { mutableStateOf(false) }
    DisposableEffect(Unit) {
        onDispose {
            onCreateSecret("")
            onJoinSecret("")
        }
    }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        PullToRefreshBox(
            isRefreshing = state.busy && state.circles.isNotEmpty(),
            onRefresh = onRefresh,
            modifier = Modifier.safeDrawingPadding().imePadding()
        ) {
            LazyColumn(Modifier.fillMaxSize(),
                contentPadding = PaddingValues(RiseSpace.margin),
                verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
                item("heading") {
                    PageTitle("Circles", "Small groups for the people in your corner.")
                }
                if (state.busy) item("loading") {
                    PageStatus("Checking your circles…")
                    if (state.circles.isEmpty()) LoadingRows()
                }
                state.error?.let { err -> item("error") { PageStatus(err, failure = true) } }
                state.notice?.let { msg -> item("notice") { PageStatus(msg) } }
                if (state.conflictReloadNeeded && !state.busy) {
                    item("reload") { PrimaryAction("Reload circles", onRefresh) }
                }

                if (state.circles.isEmpty() && !state.busy && state.error == null) {
                    item("empty") {
                        Landscape(R.drawable.rise_circle, "YOUR PEOPLE", "No active circles yet.",
                            "Join with an invitation or start a circle.")
                    }
                }
                itemsIndexed(state.circles, key = { _, circle -> "circle-" + circle.id }) { index, circle ->
                    FirstReveal(index) {
                        Column {
                            Row(verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                PersonInitial(circle.name, index)
                                Column(Modifier.weight(1f)) {
                                    Text("${circle.name} (${circle.memberCount}/${circle.capacity} · ${circle.role})",
                                        style = MaterialTheme.typography.titleLarge)
                                    CircleAction("Open circle", circle.name, !state.busy) { onOpenCircle(circle.id) }
                                }
                            }
                            HorizontalDivider()
                        }
                    }
                }
                if (state.myTransfers.isNotEmpty()) item("offers") { SectionTitle("Leadership offers") }
                items(state.myTransfers, key = { "offer-" + it.id }) { offer ->
                    val circle = state.circles.firstOrNull { it.id == offer.circleId }
                    val name = circle?.name ?: "Circle reference " + offer.circleId
                    Column {
                        Text(name, style = MaterialTheme.typography.titleMedium)
                        Text("Accepting makes you responsible for managing this circle.")
                        CircleAction("Accept leadership", name, !state.busy) { onAcceptTransfer(offer.id) }
                    }
                }
                if (state.myJoinRequests.isNotEmpty()) item("pending") { SectionTitle("Waiting for approval") }
                items(state.myJoinRequests, key = { "request-" + it.id }) { req ->
                    Column {
                        val name = state.circles.firstOrNull { it.id == req.circleId }?.name
                        Text(name ?: "Join request", style = MaterialTheme.typography.titleMedium)
                        Text("${req.status.replace('_', ' ')} · expires ${req.expiresAt.take(10)} UTC",
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (name == null) Text("Circle reference " + req.circleId,
                            style = MaterialTheme.typography.bodySmall)
                        CircleAction("Withdraw", name ?: req.circleId, !state.busy) { onWithdrawRequest(req.id) }
                    }
                }

                item("links") {
                    if (onInbox != null) PageLink("Inbox", onInbox)
                    if (onOpenRituals != null) PageLink(stringResource(R.string.open_rituals), onOpenRituals)
                }
                item("join") {
                    SectionTitle("Have an invitation?")
                    Text("The circle leader reviews your request. It expires after seven days.",
                        style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                item("join-name") {
                    OutlinedTextField(state.joinName, onJoinName, label = { Text("Circle name") },
                        supportingText = { Text("3–48 characters") }, singleLine = true, shape = MaterialTheme.shapes.medium,
                        modifier = Modifier.fillMaxWidth().testTag("joinName"))
                }
                item("join-secret") {
                    InvitationInput(state.joinSecret, onJoinSecret, "joinSecret", "Invitation secret")
                }
                item("send") {
                    OutlinedButton(onClick = onJoinSubmit,
                        enabled = !state.busy && state.joinName.trim().fits(3..48) && state.joinSecret.fits(12..128),
                        modifier = Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)) {
                        Text("Send join request")
                    }
                }
                item("create") {
                    ExpandableCard("Create a circle", creating, {
                        if (creating) onCreateSecret("")
                        creating = !creating
                    }) {
                        Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                            OutlinedTextField(state.createName, onCreateName, label = { Text("Circle name") },
                                supportingText = { Text("3–48 characters") }, singleLine = true,
                                shape = MaterialTheme.shapes.medium, modifier = Modifier.fillMaxWidth())
                            Text("Room for ${state.createCapacity} people, including you.")
                            Row(horizontalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
                                CircleAction("−", "Reduce capacity", state.createCapacity > 2) {
                                    onCreateCapacity(state.createCapacity - 1)
                                }
                                CircleAction("+", "Increase capacity", state.createCapacity < 20) {
                                    onCreateCapacity(state.createCapacity + 1)
                                }
                            }
                            InvitationInput(state.createSecret, onCreateSecret, "createSecret", "Invitation secret")
                            MagneticButton("Create circle", onCreateSubmit, Modifier.fillMaxWidth(),
                                !state.busy && state.createName.trim().fits(3..48) && state.createSecret.fits(12..128))
                        }
                    }
                }
                item("safety") { PageLink("Blocked people", onOpenBlocked) }
                item("refresh") {
                    TextButton(onClick = onRefresh, enabled = !state.busy) { Text("Refresh circles") }
                    TextButton(onClick = onBack) { Text("Back") }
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
    currentUserId: String? = null,
    onOpenChat: (() -> Unit)? = null,
    onOpenSupport: (() -> Unit)? = null,
    onPlanRitual: (() -> Unit)? = null,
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
            text = {
                Text(when {
                    title.startsWith("Transfer") -> "They’ll become leader only if they accept."
                    title.startsWith("Block") -> "This stops contact between you and revokes shared support."
                    title.startsWith("Disband") -> "Everyone will lose access and unsettled work will be cancelled."
                    else -> "This action cannot be undone."
                })
            },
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

    val stack = LocalDensity.current.fontScale > 1.25f
    val available = !state.busy && !safetyState.busy
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        LazyColumn(
            Modifier.fillMaxSize().safeDrawingPadding().imePadding(),
            contentPadding = PaddingValues(RiseSpace.margin),
            verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)
        ) {
            item("title") {
                PageTitle(circle?.name ?: "Circle", circle?.let {
                    "${it.memberCount} of ${it.capacity} places filled · ${it.role}"
                })
            }
            if (state.busy) item("loading") {
                PageStatus("Checking your circle…")
                if (circle == null) LoadingRows()
            }
            state.error?.let { item("error") { PageStatus(it, true) } }
            state.notice?.let { item("notice") { PageStatus(it) } }
            safetyState.error?.let { item("safety-error") { PageStatus(it, true) } }
            safetyState.notice?.let { item("safety-notice") { PageStatus(it) } }
            if (state.conflictReloadNeeded && !state.busy) {
                item("reload") { PrimaryAction("Reload circle state") { onLoad(circleId) } }
            }
            if (circle != null) {
                val leader = circle.role == "leader"
                val isFull = circle.memberCount >= circle.capacity
                item("together") {
                    if (onOpenChat != null) {
                        Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                            Landscape(R.drawable.rise_circle, "CIRCLE CHAT", "Check in together",
                                "Messages are shared with current members.")
                            MagneticButton("Open chat", onOpenChat, Modifier.fillMaxWidth(), available)
                        }
                    }
                    if (onOpenSupport != null) PageLink("Support & partners", onOpenSupport,
                        "Agreements, nudges and availability", enabled = available)
                    if (onPlanRitual != null) PageLink("Plan a ritual", onPlanRitual, enabled = available)
                    PageLink("Rankings & Badges", onOpenRankings, enabled = available)
                }
                if (leader && state.circleRequests.isNotEmpty()) {
                    item("pending") { SectionTitle("Pending requests") }
                    items(state.circleRequests, key = { "join-" + it.id }) { req ->
                        Column {
                            Text(req.displayName, style = MaterialTheme.typography.titleMedium)
                            Text("Expires ${req.expiresAt.take(10)} UTC", style = MaterialTheme.typography.bodyMedium)
                            Row {
                                CircleAction(if (isFull) "Full" else "Accept", req.displayName, !isFull && available) {
                                    onDecideRequest(circleId, req.id, "accept")
                                }
                                CircleAction("Reject", req.displayName, available) {
                                    onDecideRequest(circleId, req.id, "reject")
                                }
                            }
                            HorizontalDivider()
                        }
                    }
                }
                item("members") { SectionTitle("Members") }
                val members = state.members.filterNot { it.principalId in safetyState.hiddenTargets }
                if (members.isEmpty() && !state.busy && state.error == null) {
                    item("emptyMembers") {
                        Text("No member names to show right now.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                itemsIndexed(members, key = { _, it -> "member-" + it.principalId }) { index, member ->
                    val name = member.displayName
                    val id = member.principalId
                    val self = currentUserId == id || (leader && id == circle.leaderId)
                    Column {
                        Row(verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            PersonInitial(name, index)
                            Text("$name (${member.role})", style = MaterialTheme.typography.titleMedium)
                        }
                        if (!self) {
                            val actions: @Composable () -> Unit = {
                                if (leader && member.role != "leader") {
                                    CircleAction("Transfer", name, available) {
                                        confirmAction = "Transfer leadership to $name?" to { onOfferTransfer(circleId, id) }
                                    }
                                    CircleAction("Remove", name, available) {
                                        confirmAction = "Remove $name?" to { onRemoveMember(circleId, id) }
                                    }
                                }
                                CircleAction("Block", name, available) {
                                    confirmAction = "Block $name?" to { onBlock(id) }
                                }
                            }
                            if (stack) Column { actions() } else Row { actions() }
                        }
                        HorizontalDivider(Modifier.padding(top = RiseSpace.gap))
                    }
                }
                item("safety") {
                    PageLink("Report circle", { reportTarget = "circle" to circleId },
                        "Send a private report for review.", available)
                }
                if (leader) {
                    item("invitation") {
                        SectionTitle("Invitation")
                        Text("Changing the secret cancels open requests.", style = MaterialTheme.typography.bodyMedium)
                        InvitationInput(state.rotateSecretInput, onRotateInput, "rotateSecret", "New invitation secret")
                        OutlinedButton(
                            onClick = {
                                confirmAction = "Rotate invitation secret and cancel open requests?" to {
                                    onRotateSubmit(circleId)
                                }
                            },
                            enabled = available && state.rotateSecretInput.fits(12..128),
                            modifier = Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)
                        ) { Text("Rotate secret") }
                    }
                }
                item("exit") {
                    OutlinedButton(
                        onClick = {
                            confirmAction = if (leader) {
                                "Disband ${circle.name}?" to { onDisband(circleId) }
                            } else {
                                "Leave ${circle.name}?" to { onLeave(circleId) }
                            }
                        },
                        enabled = available, modifier = Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)
                    ) { Text(if (leader) "Disband circle" else "Leave circle", color = MaterialTheme.colorScheme.error) }
                }
            }
            item("back") { TextButton(onClick = onBack) { Text("Back") } }
        }
    }
}
