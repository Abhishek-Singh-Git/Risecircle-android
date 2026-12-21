package dev.risecircle.shell.core.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.R
import dev.risecircle.shell.core.network.Outcome

internal enum class DisplayState { Loading, Empty, Content, Unavailable, Denied, Unconfirmed }

internal fun <T> displayState(result: Outcome<T>?, empty: (T) -> Boolean): DisplayState =
    when (result) {
        null -> DisplayState.Loading
        is Outcome.Received -> if (empty(result.value)) DisplayState.Empty else DisplayState.Content
        is Outcome.Denied -> DisplayState.Denied
        is Outcome.Unavailable -> DisplayState.Unavailable
        Outcome.Unknown -> DisplayState.Unconfirmed
    }

// Keep safe form input hoisted. Neither an outgoing transition nor a cache may
// retain private content. The action for an unknown write should check its status.
@Composable
internal fun <T> AnimatedStateHost(
    result: Outcome<T>?,
    empty: (T) -> Boolean,
    emptyText: String,
    actionLabel: String,
    onAction: () -> Unit,
    modifier: Modifier = Modifier,
    authorizedStale: T? = null,
    content: @Composable (T) -> Unit
) {
    val state = displayState(result, empty)
    if (result is Outcome.Received && state == DisplayState.Content) {
        Box(modifier) { content(result.value) }
        return
    }
    val reduced = LocalReduceMotion.current
    key(state == DisplayState.Denied) {
        Column(modifier, verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
            AnimatedContent(
                targetState = state, label = "Status",
                transitionSpec = {
                    fadeIn(RiseMotion.response(reduced)) togetherWith fadeOut(RiseMotion.response(reduced))
                }
            ) { target ->
                val message = when (target) {
                    DisplayState.Loading -> stringResource(R.string.shell_loading)
                    DisplayState.Empty -> emptyText
                    DisplayState.Denied -> stringResource(R.string.no_access)
                    DisplayState.Unavailable -> stringResource(R.string.unavailable)
                    DisplayState.Unconfirmed -> stringResource(R.string.unconfirmed)
                    DisplayState.Content -> return@AnimatedContent
                }
                Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                    Text(message, Modifier.semantics {
                        liveRegion = LiveRegionMode.Polite
                        if (target == DisplayState.Denied || target == DisplayState.Unconfirmed) error(message)
                    }, style = MaterialTheme.typography.bodyLarge)
                    if (target == DisplayState.Loading) LoadingRows()
                }
            }
            // The caller must opt in with data still safe to show. Never retain it here.
            if (state == DisplayState.Unavailable && authorizedStale != null) {
                Text(stringResource(R.string.stale_label), style = MaterialTheme.typography.labelMedium)
                content(authorizedStale)
            }
            if (state != DisplayState.Loading) PrimaryAction(actionLabel, onAction)
        }
    }
}

@Composable
internal fun LoadingRows() {
    repeat(3) { row ->
        Spacer(Modifier.fillMaxWidth(if (row == 2) .64f else 1f).height(24.dp)
            .background(MaterialTheme.colorScheme.surfaceVariant, MaterialTheme.shapes.small))
    }
}
