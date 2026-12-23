package dev.risecircle.shell.feature.chat

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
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
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.risecircle.shell.core.realtime.RealtimeConnectionState
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.AnchoredSheet
import dev.risecircle.shell.core.ui.LoadingRows
import dev.risecircle.shell.core.ui.LocalReduceMotion
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PageTitle
import dev.risecircle.shell.core.ui.PageToolbar
import dev.risecircle.shell.core.ui.PersonInitial
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.localTimestamp
import dev.risecircle.shell.feature.circles.CirclesViewModel
import dev.risecircle.shell.feature.safety.ReportDialog
import dev.risecircle.shell.feature.safety.SafetyUiState
import dev.risecircle.shell.feature.safety.SafetyViewModel
import kotlinx.coroutines.launch

@Composable
internal fun ChatPage(
    id: String,
    session: SessionState.Authenticated,
    circles: CirclesViewModel,
    safety: SafetyViewModel,
    chat: ChatViewModel,
    back: () -> Unit
) {
    val roster by circles.ui.collectAsStateWithLifecycle()
    val moderation by safety.ui.collectAsStateWithLifecycle()
    val state by chat.uiState.collectAsStateWithLifecycle()
    val editor by chat.editor.collectAsStateWithLifecycle()
    val connection by chat.connection.collectAsStateWithLifecycle()
    LifecycleResumeEffect(id, session.sessionId) {
        circles.openCircle(id)
        onPauseOrDispose { circles.pauseDetail() }
    }
    val circle = roster.activeCircle?.takeIf { it.id == id && !roster.membershipLost }
    val membership = roster.members.firstOrNull { it.principalId == session.profile.id }
    if (circle == null || membership == null) {
        LaunchedEffect(roster.membershipLost, circle) {
            if (roster.membershipLost || circle != null) chat.loseMembership()
        }
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            LazyColumn(Modifier.safeDrawingPadding(), contentPadding = PaddingValues(RiseSpace.margin)) {
                item {
                    PageToolbar("Back", back)
                    PageTitle("Circle chat")
                    when {
                        roster.membershipLost || circle != null -> PageStatus("You no longer have access to this chat.")
                        roster.error != null -> {
                            PageStatus("Couldn’t check your membership. Reconnect to try again.", true)
                            PrimaryAction("Check again") { circles.openCircle(id) }
                        }
                        else -> LoadingRows()
                    }
                }
            }
        }
        return
    }
    val key = remember(session.sessionId, id, membership.joinedAt) {
        ChatScope(session.draftOwner(), id, membership.joinedAt)
    }
    DisposableEffect(key) {
        chat.enter(key)
        onDispose { chat.pause() }
    }
    val coroutine = rememberCoroutineScope()
    ChatScreen(
        circleName = circle.name, currentUser = session.profile.id,
        state = state, editor = editor, connection = connection, safety = moderation,
        onBack = back,
        onRefresh = {
            if (!editor.authorized) circles.openCircle(id)
            else coroutine.launch { chat.refresh(id) }
        },
        onEdit = chat::edit, onSend = chat::send, onDiscard = chat::dismissPending,
        onDelete = chat::deleteMessage, onReact = chat::react,
        onReport = { message, reason -> safety.report("message", message, reason) },
        onBlock = safety::block
    )
}

@Composable
internal fun ChatScreen(
    circleName: String,
    currentUser: String,
    state: ChatUiState,
    editor: ChatControls,
    connection: RealtimeConnectionState,
    safety: SafetyUiState,
    onBack: () -> Unit,
    onRefresh: () -> Unit,
    onEdit: (String) -> Unit,
    onSend: (String) -> Unit,
    onDiscard: (PendingChatMessage) -> Unit,
    onDelete: (String) -> Unit,
    onReact: (String, String?) -> Unit,
    onReport: (String, String) -> Unit,
    onBlock: (String) -> Unit
) {
    val visible = remember(state.messages, editor.authorized, state.circleId, safety.hiddenTargets) {
        if (!editor.authorized) emptyList() else state.messages.filter {
            it.circleId == state.circleId && it.sender.id !in safety.hiddenTargets
        }
    }
    val list = rememberLazyListState()
    val scope = rememberCoroutineScope()
    val reduced = LocalReduceMotion.current
    val away by remember { derivedStateOf { list.firstVisibleItemIndex > 0 } }
    var selected by remember(state.circleId, editor.authorized) { mutableStateOf<String?>(null) }
    val chosen = visible.firstOrNull { it.id == selected }
    if (chosen != null) {
        MessageMenu(chosen, chosen.sender.id == currentUser, { selected = null },
            onDelete, onReact, onReport, onBlock)
    }
    val wideText = LocalDensity.current.fontScale > 1.25f
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding().padding(horizontal = RiseSpace.inset)) {
            PageToolbar("Back", onBack) {
                if (away && editor.authorized) {
                    TextButton(onClick = {
                        scope.launch { if (reduced) list.scrollToItem(0) else list.animateScrollToItem(0) }
                    }, modifier = Modifier.weight(1f)) { Text("Latest") }
                }
                TextButton(onClick = onRefresh, enabled = !state.loading, modifier = Modifier.weight(1f)) {
                    Text("Refresh")
                }
            }
            if (!editor.authorized) {
                LazyColumn(verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
                    item { PageTitle("Circle chat") }
                    if (state.error == null) item { LoadingRows() }
                    else item { PageStatus(state.error, true) }
                }
                return@Column
            }
            val status = when (connection) {
                RealtimeConnectionState.Disconnected -> "Live updates paused. Refresh to check for messages."
                RealtimeConnectionState.Connecting -> "Reconnecting…"
                RealtimeConnectionState.SnapshotRequired -> "Showing recent messages only."
                RealtimeConnectionState.Connected -> "Circle chat"
            }
            val header: @Composable () -> Unit = {
                Column(Modifier.padding(bottom = RiseSpace.gap)) {
                    Text(circleName, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
                    Text(status, style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            val composeMessage: @Composable () -> Unit = {
                Composer(editor, wideText, onEdit) {
                    onSend(editor.draft)
                    scope.launch { list.scrollToItem(0) }
                }
            }
            BoxWithConstraints(Modifier.weight(1f)) {
                // Keep the same text field and focus while the keyboard changes available height.
                val compact = maxHeight < 440.dp || wideText
                val editorHeight = maxHeight * .55f
                Column(Modifier.fillMaxSize()) {
                    if (!compact) header()
                    LazyColumn(
                        Modifier.weight(1f).fillMaxWidth().testTag("chat_thread"),
                        state = list, reverseLayout = true, contentPadding = PaddingValues(vertical = RiseSpace.gap),
                        verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.Bottom)
                    ) {
                        editor.storageWarning?.let { item("storage") { PageStatus(it, true) } }
                        state.error?.let { item("error") { PageStatus(it, true) } }
                        safety.notice?.let { item("notice") { PageStatus(it) } }
                        safety.error?.let { item("safety-error") { PageStatus(it, true) } }
                        items(state.pending.asReversed(), key = { "pending-" + it.clientUuid }) { draft ->
                            PendingBubble(draft, draft.clientUuid in editor.sending, { onSend(draft.text) }) {
                                onDiscard(draft)
                            }
                        }
                        if (compact) item("connection") { header() }
                        if (visible.isEmpty() && state.error == null) item("empty") {
                            PageTitle("Start a conversation", "Share a small update with your circle.")
                        }
                        itemsIndexed(visible, key = { _, msg -> msg.id }) { index, message ->
                            val placement = if (reduced) Modifier else Modifier.animateItem(fadeOutSpec = null)
                            Box(placement) {
                                MessageBubble(message, message.sender.id == currentUser, index, wideText,
                                    !safety.busy && message.id !in editor.acting) { selected = message.id }
                            }
                        }
                        if (visible.size >= chatPageSize) item("limit") {
                            Text("Showing recent messages. Older history is unavailable.")
                        }
                    }
                    Column(Modifier.heightIn(max = editorHeight).verticalScroll(rememberScrollState())) {
                        composeMessage()
                    }
                }
            }
        }
    }
}

@Composable
private fun Composer(editor: ChatControls, stack: Boolean, onEdit: (String) -> Unit, submit: () -> Unit) {
    val size = editor.draft.codePointCount(0, editor.draft.length)
    val enabled = validMessage(editor.draft) && editor.storageWarning == null
    val field: @Composable (Modifier) -> Unit = { modifier ->
        OutlinedTextField(
            value = editor.draft, onValueChange = onEdit,
            modifier = modifier.testTag("chat_draft"), shape = MaterialTheme.shapes.medium,
            maxLines = if (stack) 2 else 4, label = { Text("Message") },
            isError = size > 2000, supportingText = {
                if (size > 1800) Text("$size of 2000 characters")
            }
        )
    }
    if (stack) {
        Column {
            field(Modifier.fillMaxWidth())
            MagneticButton("Send", submit, Modifier.fillMaxWidth(), enabled)
        }
    } else {
        Row(horizontalArrangement = Arrangement.spacedBy(RiseSpace.gap), verticalAlignment = Alignment.CenterVertically) {
            field(Modifier.weight(1f))
            MagneticButton("Send", submit, enabled = enabled)
        }
    }
}

@Composable
private fun PendingBubble(message: PendingChatMessage, busy: Boolean, retry: () -> Unit, discard: () -> Unit) {
    var confirm by remember { mutableStateOf(false) }
    Surface(Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.secondaryContainer,
        contentColor = MaterialTheme.colorScheme.onSecondaryContainer, shape = MaterialTheme.shapes.medium) {
        Column(Modifier.padding(RiseSpace.inset)) {
            Text(if (busy) "Updating…" else "Pending · delivery unconfirmed", style = MaterialTheme.typography.titleSmall)
            Text(message.text)
            if (!busy) {
                TextButton(onClick = retry) { Text("Retry send") }
                TextButton(onClick = { confirm = true }) { Text("Discard pending copy") }
            }
        }
    }
    if (confirm) ConfirmChat("Discard pending copy?", "A message already delivered will stay in the chat.",
        { confirm = false }, discard)
}

@Composable
private fun MessageBubble(
    msg: MessageViewDto, mine: Boolean, index: Int, large: Boolean, enabled: Boolean, onActions: () -> Unit
) {
    val colors = MaterialTheme.colorScheme
    val author = if (mine) "You" else msg.sender.displayName
    val time = remember(msg.createdAt) { localTimestamp(msg.createdAt) }
    val counts = remember(msg.reactions) {
        reactionLabels.mapNotNull { (kind, title) ->
            msg.reactions.count(kind).takeIf { it > 0 }?.let { "$title $it" }
        }.joinToString(" · ")
    }
    Column(Modifier.fillMaxWidth(), horizontalAlignment = if (mine) Alignment.End else Alignment.Start) {
        Surface(
            Modifier.fillMaxWidth(if (large) 1f else .88f),
            shape = RoundedCornerShape(20.dp, 20.dp, if (mine) 4.dp else 20.dp, if (mine) 20.dp else 4.dp),
            color = if (mine) colors.primaryContainer else colors.surface,
            contentColor = if (mine) colors.onPrimaryContainer else colors.onSurface
        ) {
            Column(Modifier.padding(start = RiseSpace.inset, top = 12.dp, end = RiseSpace.inset)) {
                Column(Modifier.semantics(mergeDescendants = true) {}, verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                    Row(verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                        if (!mine) PersonInitial(author, index)
                        Column {
                            Text(author, style = MaterialTheme.typography.titleSmall)
                            Text(time, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                    Text(msg.text, style = MaterialTheme.typography.bodyLarge)
                    if (counts.isNotEmpty()) Text(counts, style = MaterialTheme.typography.labelLarge)
                    msg.myReaction?.let { reactionLabels[it] }?.let {
                        Text("Your reaction · $it", style = MaterialTheme.typography.labelMedium)
                    }
                }
                TextButton(onClick = onActions, enabled = enabled,
                    modifier = Modifier.heightIn(min = RiseSpace.target).semantics {
                        contentDescription = "Message actions for $author at $time"
                    }) { Text("Actions") }
            }
        }
    }
}

private fun ReactionCountsDto.count(kind: String) = when (kind) {
    "heart" -> heart
    "clap" -> clap
    "thumbs_up" -> thumbsUp
    else -> 0
}

private enum class ChatAction { Choose, Report, Delete, Block }

@Composable
private fun MessageMenu(
    message: MessageViewDto, mine: Boolean, close: () -> Unit,
    delete: (String) -> Unit, react: (String, String?) -> Unit, report: (String, String) -> Unit,
    block: (String) -> Unit
) {
    var action by remember(message.id) { mutableStateOf(ChatAction.Choose) }
    when (action) {
        ChatAction.Choose -> AnchoredSheet(true, "Message actions", close) {
            Text("Choose one reaction. Tap yours again to remove it.")
            reactionLabels.forEach { (kind, label) ->
                val active = message.myReaction == kind
                PageLink(if (active) "Remove $label" else label, {
                    close()
                    react(message.id, if (active) null else kind)
                }, "${message.reactions.count(kind)} reactions")
            }
            if (mine) PageLink("Delete message", { action = ChatAction.Delete })
            else {
                PageLink("Report message", { action = ChatAction.Report })
                PageLink("Block sender", { action = ChatAction.Block })
            }
        }
        ChatAction.Report -> ReportDialog("message", close) { reason ->
            close()
            report(message.id, reason)
        }
        ChatAction.Delete -> ConfirmChat("Delete message?", "It will disappear for everyone.", close) {
            delete(message.id)
        }
        ChatAction.Block -> ConfirmChat("Block ${message.sender.displayName}?",
            "This stops contact and revokes shared support.", close) { block(message.sender.id) }
    }
}

@Composable
private fun ConfirmChat(title: String, detail: String, close: () -> Unit, confirm: () -> Unit) {
    AlertDialog(onDismissRequest = close, title = { Text(title) }, text = { Text(detail) },
        confirmButton = { TextButton(onClick = { close(); confirm() }) { Text("Confirm") } },
        dismissButton = { TextButton(onClick = close) { Text("Cancel") } })
}
