package dev.risecircle.shell.core.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.error
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

@Composable
internal fun PageTitle(title: String, detail: String? = null, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(RiseSpace.unit)) {
        // Keep the measured title and its accessibility paragraph at the same available width.
        Text(title, Modifier.fillMaxWidth().semantics { heading() }, style = MaterialTheme.typography.headlineLarge)
        if (detail != null) Text(detail, style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
internal fun SectionTitle(label: String) {
    Text(label, Modifier.padding(top = RiseSpace.gap).semantics { heading() },
        style = MaterialTheme.typography.headlineSmall)
}

@Composable
internal fun PageStatus(message: String, failure: Boolean = false, modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    Surface(
        modifier.fillMaxWidth().semantics(mergeDescendants = true) {
            liveRegion = LiveRegionMode.Polite
            if (failure) error(message)
        },
        shape = MaterialTheme.shapes.medium,
        color = if (failure) colors.errorContainer else colors.primaryContainer,
        contentColor = if (failure) colors.onErrorContainer else colors.onPrimaryContainer
    ) {
        Text(message, Modifier.padding(RiseSpace.inset), style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
internal fun PageLink(label: String, onClick: () -> Unit, detail: String? = null, enabled: Boolean = true) {
    val ink = MaterialTheme.colorScheme.primary
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(vertical = 12.dp),
        horizontalArrangement = Arrangement.spacedBy(RiseSpace.gap),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.titleMedium, color = ink)
            if (detail != null) Text(detail, style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Canvas(Modifier.size(20.dp)) {
            val x = if (layoutDirection == LayoutDirection.Ltr) 1 else -1
            val tip = center + Offset(3.dp.toPx() * x, 0f)
            for (side in -1..1 step 2) {
                drawLine(ink, tip, tip + Offset(-6.dp.toPx() * x, 6.dp.toPx() * side),
                    2.dp.toPx(), StrokeCap.Round)
            }
        }
    }
    HorizontalDivider()
}

@Composable
internal fun PersonInitial(name: String, index: Int = 0) {
    val colors = MaterialTheme.colorScheme
    if (LocalDensity.current.fontScale <= 1.3f) {
        val letter = name.trim().let { if (it.isEmpty()) "" else it.substring(0, it.offsetByCodePoints(0, 1)) }
        val fill = when (index % 3) {
            0 -> colors.primaryContainer
            1 -> colors.secondaryContainer
            else -> colors.tertiaryContainer
        }
        val ink = when (index % 3) {
            0 -> colors.onPrimaryContainer
            1 -> colors.onSecondaryContainer
            else -> colors.onTertiaryContainer
        }
        Initial(letter, fill, ink)
    }
}

@Composable
internal fun PageToolbar(
    back: String,
    onBack: () -> Unit,
    actions: @Composable RowScope.() -> Unit = {}
) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        TextButton(onClick = onBack, modifier = Modifier.weight(1f).heightIn(min = RiseSpace.target)) {
            Text(back, Modifier.weight(1f))
        }
        actions()
    }
}

internal fun localTimestamp(value: String): String = runCatching {
    DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT)
        .withZone(ZoneId.systemDefault()).format(Instant.parse(value))
}.getOrDefault("Time unavailable")
