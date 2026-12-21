package dev.risecircle.shell.core.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.updateTransition
import androidx.compose.animation.expandHorizontally
import androidx.compose.animation.shrinkHorizontally
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.PressInteraction
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.isSpecified
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.R
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch

@Composable
internal fun MagneticButton(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true
) {
    val source = remember { MutableInteractionSource() }
    val reduced = LocalReduceMotion.current
    var pull by remember { mutableStateOf(Offset.Zero) }
    var pressed by remember { mutableStateOf(false) }
    var middle by remember { mutableStateOf(Offset.Zero) }
    LaunchedEffect(source, enabled, reduced) {
        pressed = false
        pull = Offset.Zero
        if (enabled && !reduced) source.interactions.collect { interaction ->
            when (interaction) {
                is PressInteraction.Press -> {
                    pressed = true
                    if (interaction.pressPosition.isSpecified) {
                        pull = (interaction.pressPosition - middle) * .06f
                    }
                }
                is PressInteraction.Release, is PressInteraction.Cancel -> {
                    pressed = false
                    pull = Offset.Zero
                }
                else -> Unit
            }
        }
    }
    val transition = updateTransition(pressed, label = "Press")
    val scale by transition.animateFloat({ RiseMotion.response(reduced) }, label = "Compression") {
        if (it) .975f else 1f
    }
    val x by animateFloatAsState(pull.x, RiseMotion.response(reduced), label = "Touch x")
    val y by animateFloatAsState(pull.y, RiseMotion.response(reduced), label = "Touch y")
    Button(
        onClick = onClick,
        enabled = enabled,
        interactionSource = source,
        shape = MaterialTheme.shapes.medium,
        modifier = modifier.heightIn(min = 56.dp).onSizeChanged {
            middle = Offset(it.width / 2f, it.height / 2f)
        }.graphicsLayer {
            val limit = 4.dp.toPx()
            translationX = x.coerceIn(-limit, limit)
            translationY = y.coerceIn(-limit, limit)
            scaleX = scale
            scaleY = scale
        }
    ) { Text(label) }
}

// The owner of the action supplies confirmation from its actual result.
// An ordinary labelled button always provides the same action without a gesture.
@Composable
internal fun HoldToCompleteButton(
    label: String,
    onComplete: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true
) {
    val current by rememberUpdatedState(onComplete)
    val haptics = rememberRiseHaptics()
    val reduced = LocalReduceMotion.current
    var fraction by remember(enabled) { mutableFloatStateOf(0f) }
    var holding by remember(enabled) { mutableStateOf(false) }
    val progress by animateFloatAsState(
        fraction, RiseMotion.response(reduced || holding), label = "Hold"
    )
    Column(modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier.fillMaxWidth().heightIn(min = 56.dp).clip(MaterialTheme.shapes.medium)
                .background(MaterialTheme.colorScheme.primaryContainer)
                .testTag("hold_surface").clearAndSetSemantics {}
                .pointerInput(enabled, reduced, haptics) {
                    if (!enabled) return@pointerInput
                    detectTapGestures(onPress = {
                        coroutineScope {
                            holding = true
                            fraction = 0f
                            // Real elapsed time, independent of animation duration scale.
                            val timer = launch {
                                val start = withFrameNanos { it }
                                var tick = 0
                                while (true) {
                                    val elapsed = withFrameNanos { (it - start) / 1_000_000L }
                                    if (elapsed >= RiseMotion.HoldMs) break
                                    val part = elapsed.toFloat() / RiseMotion.HoldMs
                                    if (!reduced) fraction = part
                                    if (part >= (tick + 1) / 3f && tick < 2) {
                                        tick++
                                        haptics.tick()
                                    }
                                }
                                fraction = 1f
                                haptics.confirm()
                                current()
                            }
                            try {
                                tryAwaitRelease()
                            } finally {
                                timer.cancel()
                                holding = false
                                fraction = 0f
                            }
                        }
                    })
                },
            contentAlignment = Alignment.Center
        ) {
            Text(
                stringResource(R.string.hold_action, label), Modifier.padding(RiseSpace.inset),
                color = MaterialTheme.colorScheme.onPrimaryContainer
            )
            LinearProgressIndicator(
                progress = { progress.coerceIn(0f, 1f) },
                modifier = Modifier.fillMaxWidth().align(Alignment.BottomCenter)
            )
        }
        TextButton(
            onClick = { haptics.confirm(); current() }, enabled = enabled,
            modifier = Modifier.heightIn(min = RiseSpace.target)
        ) { Text(label) }
    }
}

@Composable
internal fun SwipeToConfirm(
    label: String,
    onConfirm: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true
) {
    val haptics = rememberRiseHaptics()
    val current by rememberUpdatedState(onConfirm)
    val rtl = LocalLayoutDirection.current == LayoutDirection.Rtl
    val reduced = LocalReduceMotion.current
    var fraction by remember(enabled, rtl) { mutableFloatStateOf(0f) }
    var dragging by remember(enabled, rtl) { mutableStateOf(false) }
    val position by animateFloatAsState(
        fraction, RiseMotion.settle(reduced || dragging), label = "Swipe"
    )
    Column(modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
        Text(stringResource(R.string.swipe_action, label), Modifier.padding(vertical = RiseSpace.gap))
        Box(
            Modifier.fillMaxWidth().clip(CircleShape).background(MaterialTheme.colorScheme.surfaceVariant)
                .testTag("swipe_surface").clearAndSetSemantics {}
                .pointerInput(enabled, rtl, haptics) {
                    if (!enabled) return@pointerInput
                    var ticked = false
                    detectHorizontalDragGestures(
                        onDragStart = { dragging = true; ticked = false },
                        onDragCancel = { dragging = false; fraction = 0f },
                        onDragEnd = {
                            val reached = RiseMotion.confirmSwipe(fraction)
                            dragging = false
                            fraction = 0f
                            if (reached) {
                                haptics.confirm()
                                current()
                            } else haptics.reject()
                        }
                    ) { change, delta ->
                        change.consume()
                        val travel = size.width - RiseSpace.target.toPx()
                        if (travel > 0f) {
                            fraction = (fraction + delta * (if (rtl) -1 else 1) / travel).coerceIn(0f, 1f)
                            if (!ticked && RiseMotion.confirmSwipe(fraction)) {
                                ticked = true
                                haptics.tick()
                            }
                        }
                    }
                }
        ) {
            Box(Modifier.fillMaxWidth(position.coerceIn(0f, 1f)).height(RiseSpace.target)
                .background(MaterialTheme.colorScheme.primaryContainer))
            var width by remember { mutableIntStateOf(0) }
            Box(Modifier.fillMaxWidth().onSizeChanged { width = it.width }) {
                Box(Modifier.size(RiseSpace.target).graphicsLayer {
                    translationX = (width - size.width).coerceAtLeast(0f) * position.coerceIn(0f, 1f) *
                        (if (rtl) -1f else 1f)
                }.background(MaterialTheme.colorScheme.primary, CircleShape), Alignment.Center) {
                    Text(if (rtl) "←" else "→", color = MaterialTheme.colorScheme.onPrimary)
                }
            }
        }
        TextButton(
            onClick = { haptics.confirm(); current() }, enabled = enabled,
            modifier = Modifier.heightIn(min = RiseSpace.target)
        ) { Text(label) }
    }
}

@Composable
internal fun MorphFab(
    label: String,
    expanded: Boolean,
    onClick: () -> Unit,
    icon: @Composable () -> Unit,
    modifier: Modifier = Modifier
) {
    val reduced = LocalReduceMotion.current
    FloatingActionButton(
        onClick = onClick, shape = RoundedCornerShape(50),
        modifier = modifier.semantics { contentDescription = label }
    ) {
        Row(Modifier.padding(horizontal = RiseSpace.inset).clearAndSetSemantics {},
            verticalAlignment = Alignment.CenterVertically) {
            icon()
            AnimatedVisibility(
                expanded,
                enter = expandHorizontally(RiseMotion.settle(reduced)),
                exit = shrinkHorizontally(RiseMotion.settle(reduced))
            ) { Text(label, Modifier.padding(start = RiseSpace.gap)) }
        }
    }
}
