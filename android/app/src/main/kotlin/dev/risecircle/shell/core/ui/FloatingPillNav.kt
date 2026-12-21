package dev.risecircle.shell.core.ui

import android.app.ActivityManager
import android.os.Build
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.blur
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.R

internal enum class ShellTab(val label: Int) {
    Today(R.string.today), Circles(R.string.circles), Challenges(R.string.challenges),
    Rankings(R.string.rankings), Profile(R.string.profile)
}

@Composable
internal fun FloatingPillNav(selected: ShellTab, onSelect: (ShellTab) -> Unit) {
    val context = LocalContext.current
    val view = LocalView.current
    val reduced = LocalReduceMotion.current
    val glass = !reduced && Build.VERSION.SDK_INT >= 31 && remember(context, view) {
        view.isHardwareAccelerated &&
            context.getSystemService(ActivityManager::class.java)?.isLowRamDevice == false
    }
    val palette = MaterialTheme.colorScheme
    val haptics = rememberRiseHaptics()
    val position by animateFloatAsState(
        selected.ordinal.toFloat(), RiseMotion.settle(reduced), label = "Selected section"
    )
    val rtl = LocalLayoutDirection.current == LayoutDirection.Rtl
    Surface(
        modifier = Modifier.fillMaxWidth().windowInsetsPadding(
            WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)
        ).padding(horizontal = RiseSpace.inset, vertical = RiseSpace.gap),
        shape = CircleShape, color = palette.surface, shadowElevation = RiseSpace.floating
    ) {
        BoxWithConstraints(Modifier.padding(RiseSpace.unit)) {
            val count = ShellTab.entries.size
            val cell = (maxWidth / count).coerceAtLeast(RiseSpace.target)
            val density = LocalDensity.current
            val showText = cell >= 64.dp * density.fontScale
            if (glass) {
                val tint = remember(palette) {
                    Brush.horizontalGradient(listOf(palette.primaryContainer, palette.surface, palette.tertiaryContainer))
                }
                // The blurred layer contains colour only. Text and private pixels never enter the blur.
                Box(Modifier.matchParentSize().blur(12.dp).background(tint))
                Box(Modifier.matchParentSize().background(palette.surface.copy(alpha = .66f)))
            }
            val scroll = rememberScrollState()
            LaunchedEffect(selected, cell, density) {
                if (scroll.maxValue > 0) scroll.scrollTo(with(density) { cell.roundToPx() } * selected.ordinal)
            }
            Box(Modifier.horizontalScroll(scroll)) {
                Box(Modifier.matchParentSize()) {
                    Box(Modifier.width(cell).fillMaxHeight().graphicsLayer {
                        translationX = position * size.width * (if (rtl) -1f else 1f)
                    }.background(palette.primaryContainer, CircleShape))
                }
                Row(Modifier.selectableGroup()) {
                    ShellTab.entries.forEach { tab ->
                        val title = stringResource(tab.label)
                        val active = tab == selected
                        val ink = if (active) palette.onPrimaryContainer else palette.onSurface
                        Column(
                            Modifier.width(cell).heightIn(min = RiseSpace.target)
                                .testTag("tab_" + tab.name)
                                .selectable(selected = active, role = Role.Tab, onClick = {
                                    if (!active) {
                                        haptics.tick()
                                        onSelect(tab)
                                    }
                                }).semantics { contentDescription = title }
                                .padding(vertical = RiseSpace.gap),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center
                        ) {
                            SectionGlyph(tab, ink)
                            if (showText) Text(title, Modifier.clearAndSetSemantics {},
                                style = MaterialTheme.typography.labelSmall, color = ink)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SectionGlyph(tab: ShellTab, ink: androidx.compose.ui.graphics.Color) {
    val line = remember { Stroke(width = 2f, cap = StrokeCap.Round) }
    Canvas(Modifier.size(24.dp)) {
        val unit = size.width / 24f
        // Work in a 24-unit coordinate system, with a rounded two-unit outline.
        drawContext.canvas.save()
        drawContext.canvas.scale(unit, unit)
        try {
            when (tab) {
                ShellTab.Today -> {
                    drawArc(ink, 180f, 180f, false, Offset(5f, 9f), Size(14f, 14f), style = line)
                    drawLine(ink, Offset(3f, 17f), Offset(21f, 17f), 2f, StrokeCap.Round)
                    drawLine(ink, Offset(12f, 4f), Offset(12f, 5f), 2f, StrokeCap.Round)
                }
                ShellTab.Circles -> {
                    drawCircle(ink, 6f, Offset(9f, 12f), style = line)
                    drawCircle(ink, 6f, Offset(15f, 12f), style = line)
                }
                ShellTab.Challenges -> {
                    drawCircle(ink, 9f, Offset(12f, 12f), style = line)
                    drawLine(ink, Offset(8f, 12f), Offset(11f, 15f), 2f, StrokeCap.Round)
                    drawLine(ink, Offset(11f, 15f), Offset(16f, 9f), 2f, StrokeCap.Round)
                }
                ShellTab.Rankings -> repeat(3) { i ->
                    val x = 5f + 7f * i
                    val top = when (i) { 0 -> 12f; 1 -> 5f; else -> 9f }
                    drawLine(ink, Offset(x, top), Offset(x, 19f), 2f, StrokeCap.Round)
                }
                ShellTab.Profile -> {
                    drawCircle(ink, 4f, Offset(12f, 7f), style = line)
                    drawArc(ink, 180f, 180f, false, Offset(4f, 14f), Size(16f, 12f), style = line)
                }
            }
        } finally {
            drawContext.canvas.restore()
        }
    }
}
