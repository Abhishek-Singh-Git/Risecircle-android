package dev.risecircle.shell.core.navigation

import androidx.compose.foundation.layout.*
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import dev.risecircle.shell.R
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.CircleMark
import dev.risecircle.shell.core.ui.LoadingRows
import dev.risecircle.shell.core.ui.RiseSpace

// NavHost remembers its graph. Read the live session inside each destination,
// including outgoing entries, instead of closing over the first session snapshot.
internal val LocalSession = compositionLocalOf<SessionState> { SessionState.Restoring }

@Composable
internal fun SessionGate(content: @Composable (SessionState.Authenticated) -> Unit) {
    val active = LocalSession.current as? SessionState.Authenticated ?: return
    key(active.sessionId) { content(active) }
}

internal inline fun <reified T : Any> NavGraphBuilder.memberScreen(
    crossinline screen: @Composable (NavBackStackEntry) -> Unit
) {
    composable<T> { entry -> SessionGate { screen(entry) } }
}

internal inline fun <reified T : Any> NavGraphBuilder.publicScreen(
    crossinline screen: @Composable () -> Unit
) {
    composable<T> {
        if (LocalSession.current is SessionState.SignedOut) screen()
    }
}

@Composable
internal fun SessionPlaceholder() {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(Modifier.safeDrawingPadding().padding(RiseSpace.margin),
            verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)) {
            CircleMark()
            Text(stringResource(R.string.restoring), Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.headlineSmall)
            LoadingRows()
        }
    }
}
