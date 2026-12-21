package dev.risecircle.shell.core.ui

import androidx.compose.animation.core.FiniteAnimationSpec
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.spring
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.unit.dp

internal object RiseSpace {
    val unit = 4.dp
    val gap = 8.dp
    val inset = 16.dp
    val margin = 24.dp
    val target = 48.dp
    val floating = 6.dp
}

internal val LocalReduceMotion = compositionLocalOf { false }

@Composable
internal fun systemReducesMotion(): Boolean {
    val scale = rememberCoroutineScope().coroutineContext[MotionDurationScale]
    return scale != null && scale.scaleFactor == 0f
}

internal object RiseMotion {
    const val FadeMs = 180
    const val HoldMs = 1200L
    const val Threshold = .85f

    fun <T> response(reduced: Boolean): FiniteAnimationSpec<T> =
        if (reduced) snap() else spring(dampingRatio = .84f, stiffness = 660f)

    fun <T> settle(reduced: Boolean): FiniteAnimationSpec<T> =
        if (reduced) snap() else spring(dampingRatio = .91f, stiffness = 390f)

    fun revealDelay(index: Int) = index.coerceIn(0, 5) * 48
    fun confirmSwipe(fraction: Float) = fraction >= Threshold
}
