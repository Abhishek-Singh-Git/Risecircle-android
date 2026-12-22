package dev.risecircle.shell.core.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import dev.risecircle.shell.core.network.Outcome

@Composable
internal fun JournalPage(
    title: String, detail: String?, back: (() -> Unit)?,
    modifier: Modifier = Modifier, list: LazyListState = rememberLazyListState(),
    brand: Boolean = false, content: LazyListScope.() -> Unit
) {
    LazyColumn(
        modifier.fillMaxSize().safeDrawingPadding().imePadding(),
        state = list, contentPadding = PaddingValues(RiseSpace.margin),
        verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)
    ) {
        if (brand) item("brand") { CircleMark() }
        if (back != null) item("back") { PageToolbar("Back", back) }
        item("header") { PageTitle(title, detail) }
        content()
    }
}

@Composable
internal fun QuietAction(label: String, enabled: Boolean = true, action: () -> Unit) {
    OutlinedButton(onClick = action, enabled = enabled,
        modifier = Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)) {
        Text(label)
    }
}

@Composable
internal fun JournalField(
    label: String, value: String, limit: Int, numeric: Boolean = false,
    enabled: Boolean = true, change: (String) -> Unit
) {
    OutlinedTextField(value, { next ->
        if (next.codePointCount(0, next.length) <= limit && (!numeric || next.all { it in '0'..'9' })) change(next)
    }, Modifier.fillMaxWidth(), label = { Text(label) }, enabled = enabled, singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = if (numeric) KeyboardType.Number else KeyboardType.Text))
}

@Composable
internal fun QuietText(label: String) {
    Text(label, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

internal fun LazyListScope.loadNotice(
    loading: Boolean, error: String?, retry: () -> Unit, notice: String? = null
) {
    if (notice != null) item("notice") { PageStatus(notice) }
    if (loading) item("loading") {
        PageStatus("Checking for updates…")
        LoadingRows()
    } else if (error != null) item("error") {
        PageStatus(error, failure = true)
        QuietAction("Refresh", action = retry)
    }
}

internal fun Outcome<*>.issue(): String = when (this) {
    is Outcome.Denied -> when (status) {
        401 -> "Sign in again to continue."
        403, 404 -> "Access is unavailable. Refresh to check again."
        409 -> "This changed. Refresh and review before trying again."
        else -> "Request declined · " + problem.name.lowercase().replace('_', ' ')
    }
    is Outcome.Unavailable -> "Can’t reach RiseCircle right now. Check your connection."
    Outcome.Unknown -> "Couldn’t confirm the result. Refresh before trying again."
    is Outcome.Received -> error("Expected an unsuccessful result")
}
