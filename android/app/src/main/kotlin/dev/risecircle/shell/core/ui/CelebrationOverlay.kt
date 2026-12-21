package dev.risecircle.shell.core.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.*
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

// Only feed a screen-local, confirmed completion counter. Never store a user or event ID.
@Composable
internal fun BoxScope.CelebrationOverlay(confirmedCount: Int) {
    val reduced = LocalReduceMotion.current
    var shown by rememberSaveable { mutableIntStateOf(0) }
    val time = remember { Animatable(1f) }
    var visible by remember { mutableStateOf(false) }
    LaunchedEffect(confirmedCount, reduced) {
        if (confirmedCount <= shown) return@LaunchedEffect
        shown = confirmedCount
        if (reduced) return@LaunchedEffect
        time.snapTo(0f)
        visible = true
        try {
            time.animateTo(1f, tween(640))
        } finally {
            visible = false
        }
    }
    if (!visible || reduced) return
    val palette = MaterialTheme.colorScheme
    val rays = remember {
        Array(12) { i ->
            val angle = 2 * PI * i / 12
            Offset(cos(angle).toFloat(), sin(angle).toFloat())
        }
    }
    val ring = remember { Stroke(2f) }
    Canvas(Modifier.matchParentSize()) {
        val t = time.value
        val radius = size.minDimension * (.12f + .29f * t)
        drawCircle(palette.primary, radius, alpha = (1 - t) * .65f, style = ring)
        rays.forEachIndexed { index, ray ->
            val color = when (index % 3) {
                0 -> palette.primary
                1 -> palette.secondary
                else -> amber
            }
            drawCircle(color, 3.dp.toPx(), center + ray * radius + Offset(0f, 10.dp.toPx() * t * t),
                alpha = 1 - t)
        }
    }
}
