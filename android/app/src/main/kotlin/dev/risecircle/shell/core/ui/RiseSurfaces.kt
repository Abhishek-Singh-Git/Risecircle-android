package dev.risecircle.shell.core.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.MutableTransitionState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.nestedscroll.*
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.Velocity
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import dev.risecircle.shell.R

@Composable
internal fun InteractiveProgress(label: String, fraction: Float, onDetails: () -> Unit) {
    val value = fraction.coerceIn(0f, 1f)
    val shown by animateFloatAsState(value, RiseMotion.settle(LocalReduceMotion.current), label = "Progress")
    Row(Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)
        .clickable(role = Role.Button, onClick = onDetails)
        .semantics(mergeDescendants = true) { progressBarRangeInfo = ProgressBarRangeInfo(value, 0f..1f) }
        .padding(vertical = RiseSpace.gap),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(RiseSpace.inset)
    ) {
        CircularProgressIndicator(progress = { shown.coerceIn(0f, 1f) },
            modifier = Modifier.size(40.dp).clearAndSetSemantics {})
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
    }
}

@Composable
internal fun ExpandableCard(
    label: String,
    expanded: Boolean,
    onToggle: () -> Unit,
    content: @Composable () -> Unit
) {
    val reduced = LocalReduceMotion.current
    val feedback = rememberRiseHaptics()
    val description = stringResource(if (expanded) R.string.expanded else R.string.collapsed)
    Surface(shape = MaterialTheme.shapes.medium, color = MaterialTheme.colorScheme.surface) {
        Column {
            Row(Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)
                .combinedClickable(role = Role.Button, onClick = onToggle,
                    onLongClick = { feedback.longPress(); onToggle() })
                .semantics { stateDescription = description }.padding(RiseSpace.inset),
                verticalAlignment = Alignment.CenterVertically) {
                Text(label, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
                Text(if (expanded) "−" else "+", Modifier.clearAndSetSemantics {})
            }
            AnimatedVisibility(expanded,
                enter = expandVertically(RiseMotion.settle(reduced)) + fadeIn(RiseMotion.response(reduced)),
                exit = shrinkVertically(RiseMotion.settle(reduced)) + fadeOut(RiseMotion.response(reduced))
            ) {
                Box(Modifier.padding(horizontal = RiseSpace.inset).padding(bottom = RiseSpace.inset)) { content() }
            }
        }
    }
}

// Key the caller's list items by stable IDs. Only the initial visible cohort enters.
@Composable
internal fun FirstReveal(index: Int, content: @Composable () -> Unit) {
    val skip = LocalReduceMotion.current || index !in 0..5
    var seen by rememberSaveable { mutableStateOf(false) }
    val entrance = remember { MutableTransitionState(skip || seen).apply { targetState = true } }
    LaunchedEffect(Unit) { seen = true }
    if (skip) {
        content()
    } else {
        val delay = RiseMotion.revealDelay(index)
        AnimatedVisibility(entrance,
            enter = fadeIn(tween(RiseMotion.FadeMs, delay)) +
                slideInVertically(tween(RiseMotion.FadeMs, delay)) { it / 6 }
        ) { content() }
    }
}

@Composable
internal fun AnchoredSheet(
    open: Boolean,
    title: String,
    onDismiss: () -> Unit,
    content: @Composable ColumnScope.() -> Unit
) {
    val reduced = LocalReduceMotion.current
    val visibility = remember { MutableTransitionState(false) }
    visibility.targetState = open
    if (!open && visibility.isIdle && !visibility.currentState) return
    val close by rememberUpdatedState(onDismiss)
    var height by remember { mutableIntStateOf(0) }
    var offset by remember { mutableFloatStateOf(0f) }
    val y by animateFloatAsState(offset, RiseMotion.settle(reduced || offset > 0), label = "Sheet")
    val drag = rememberDraggableState { delta -> offset = (offset + delta).coerceIn(0f, height.toFloat()) }
    val connection = remember(drag) {
        object : NestedScrollConnection {
            override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset {
                if (available.y >= 0 || offset == 0f) return Offset.Zero
                val before = offset
                drag.dispatchRawDelta(available.y)
                return Offset(0f, offset - before)
            }

            override fun onPostScroll(consumed: Offset, available: Offset, source: NestedScrollSource): Offset {
                if (source != NestedScrollSource.UserInput || available.y <= 0) return Offset.Zero
                val before = offset
                drag.dispatchRawDelta(available.y)
                return Offset(0f, offset - before)
            }

            fun settle(velocity: Float) {
                if (height > 0 && (offset > height * .32f || velocity > height * 2f)) close()
                offset = 0f
            }

            override suspend fun onPreFling(available: Velocity): Velocity {
                if (offset == 0f) return Velocity.Zero
                settle(available.y)
                return Velocity(0f, available.y)
            }
        }
    }
    Dialog(onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Box(Modifier.fillMaxSize()) {
            val fade = RiseMotion.response<Float>(reduced)
            androidx.compose.animation.AnimatedVisibility(visibleState = visibility,
                enter = fadeIn(fade), exit = fadeOut(fade)) {
                Box(Modifier.fillMaxSize()) {
                    Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.scrim.copy(alpha = .24f))
                        .clickable(onClick = onDismiss).clearAndSetSemantics {})
                    Surface(
                        Modifier.align(Alignment.BottomCenter).animateEnterExit(
                            enter = slideInVertically(RiseMotion.settle(reduced)) { it },
                            exit = slideOutVertically(RiseMotion.settle(reduced)) { it }
                        ).fillMaxWidth().safeDrawingPadding().imePadding()
                            .graphicsLayer { translationY = y }.onSizeChanged { height = it.height }
                            .nestedScroll(connection).animateContentSize(RiseMotion.settle(reduced))
                            .semantics { paneTitle = title },
                        shape = MaterialTheme.shapes.large
                    ) {
                        Column(Modifier.padding(horizontal = RiseSpace.margin)) {
                            Box(Modifier.fillMaxWidth().height(RiseSpace.target)
                                .draggable(drag, Orientation.Vertical, onDragStopped = { connection.settle(it) }),
                                contentAlignment = Alignment.Center) {
                                Spacer(Modifier.size(36.dp, RiseSpace.unit)
                                    .background(MaterialTheme.colorScheme.outline, CircleShape))
                            }
                            Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
                            Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState())
                                .padding(vertical = RiseSpace.inset), content = content)
                            TextButton(onClick = onDismiss) { Text(stringResource(R.string.close_sheet)) }
                        }
                    }
                }
            }
        }
    }
}
