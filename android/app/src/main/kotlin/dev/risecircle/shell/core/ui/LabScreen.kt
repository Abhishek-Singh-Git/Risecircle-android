package dev.risecircle.shell.core.ui

import android.os.Build
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.risecircle.shell.R

@Composable
fun LabRoute(
    model: LabViewModel,
    openDetails: () -> Unit,
    openAuth: () -> Unit = {},
    detailsModifier: Modifier = Modifier
) {
    val state by model.state.collectAsStateWithLifecycle()
    CheckEffect(LocalLifecycleOwner.current.lifecycle, state.key, model::startOnce)
    LabScreen(state, model::accept, openDetails, openAuth, detailsModifier)
}

@Composable
internal fun CheckEffect(lifecycle: Lifecycle, key: Int, onStart: (Int) -> Unit) {
    val current by rememberUpdatedState(onStart)
    DisposableEffect(lifecycle, key) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_START) current(key)
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }
}

@Composable
private fun Page(title: String, titleModifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(Modifier.fillMaxSize()) {
        Column(
            Modifier.fillMaxSize().safeDrawingPadding().imePadding()
                .verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            Text(title, titleModifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
            content()
        }
    }
}

@Composable
internal fun LabScreen(
    state: LabState,
    accept: (LabAction) -> Unit,
    openDetails: () -> Unit,
    openAuth: () -> Unit = {},
    detailsModifier: Modifier = Modifier
) {
    var temporary by remember { mutableIntStateOf(0) }
    var saved by rememberSaveable { mutableIntStateOf(0) }

    Page(stringResource(R.string.title)) {
        Text(stringResource(R.string.intro))
        OutlinedTextField(
            value = state.draft,
            onValueChange = { accept(LabAction.Edit(it)) },
            label = { Text(stringResource(R.string.draft)) },
            singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
            modifier = Modifier.fillMaxWidth().testTag("draft")
        )
        val status = Modifier.testTag("status").semantics { liveRegion = LiveRegionMode.Polite }
        when (val result = state.check) {
            CheckState.Loading -> {
                Text(stringResource(R.string.loading), status)
                LinearProgressIndicator(Modifier.fillMaxWidth())
            }
            CheckState.Error -> {
                val message = stringResource(R.string.failed)
                Text(message, status.semantics { error(message) }, color = MaterialTheme.colorScheme.error)
            }
            is CheckState.Ready -> Text(stringResource(R.string.ready, result.checkedAt.toString()), status)
        }
        Text(stringResource(R.string.checks, state.starts), Modifier.testTag("starts"))
        Button(
            onClick = { accept(LabAction.Retry) },
            enabled = state.check != CheckState.Loading,
            modifier = Modifier.testTag("retry").heightIn(min = 48.dp)
        ) { Text(stringResource(R.string.retry)) }
        OutlinedButton(
            onClick = { temporary++ },
            modifier = Modifier.testTag("temporary").heightIn(min = 48.dp)
        ) { Text(stringResource(R.string.temporary, temporary)) }
        OutlinedButton(
            onClick = { saved++ },
            modifier = Modifier.testTag("saved").heightIn(min = 48.dp)
        ) { Text(stringResource(R.string.remembered, saved)) }
        Button(onClick = openDetails, modifier = detailsModifier.testTag("details").heightIn(min = 48.dp)) {
            Text(stringResource(R.string.details))
        }
        OutlinedButton(onClick = openAuth, modifier = Modifier.testTag("account").heightIn(min = 48.dp)) {
            Text("Account & Sign-In")
        }
    }
}

@Composable
fun DeviceDetails(titleModifier: Modifier = Modifier, back: () -> Unit) {
    val scale = LocalConfiguration.current.fontScale
    Page(stringResource(R.string.details_title), titleModifier) {
        Text(stringResource(R.string.device, Build.VERSION.SDK_INT, scale))
        OutlinedButton(onClick = back, modifier = Modifier.heightIn(min = 48.dp)) {
            Text(stringResource(R.string.back))
        }
        InteractionPractice()
    }
}

// Debug-only, local feedback. This never invokes an account or product action.
@Composable
private fun InteractionPractice() {
    var expanded by rememberSaveable { mutableStateOf(false) }
    var held by rememberSaveable { mutableStateOf(false) }
    var swiped by rememberSaveable { mutableStateOf(false) }
    var sheet by remember { mutableStateOf(false) }
    var completions by rememberSaveable { mutableIntStateOf(0) }
    val count = (if (held) 1 else 0) + (if (swiped) 1 else 0)
    Box {
        ExpandableCard(stringResource(R.string.interaction_lab), expanded, { expanded = !expanded }) {
            Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                InteractiveProgress(stringResource(R.string.practice_progress, count), count / 2f) { sheet = true }
                if (!held) HoldToCompleteButton(stringResource(R.string.practice_hold), {
                    if (!held && swiped) completions++
                    held = true
                })
                if (!swiped) SwipeToConfirm(stringResource(R.string.practice_swipe), {
                    if (!swiped && held) completions++
                    swiped = true
                })
                if (count == 2) {
                    Text(stringResource(R.string.practice_done), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                }
                MorphFab(
                    label = stringResource(R.string.practice_reset),
                    expanded = count == 2,
                    onClick = { held = false; swiped = false },
                    icon = { Text("↺") }
                )
            }
        }
        CelebrationOverlay(completions)
    }
    AnchoredSheet(sheet, stringResource(R.string.interaction_lab), onDismiss = { sheet = false }) {
        Text(stringResource(R.string.interaction_note))
    }
}
