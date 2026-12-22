package dev.risecircle.shell.core.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp

@Composable
fun CircleMark() {
    val colors = MaterialTheme.colorScheme
    Canvas(Modifier.size(32.dp)) {
        drawCircle(colors.primary, 12.dp.toPx(), style = Stroke(2.dp.toPx()))
        repeat(3) { index ->
            val color = when (index) {
                0 -> colors.primary
                1 -> colors.secondary
                else -> amber
            }
            val point = when (index) {
                0 -> Offset(center.x, 4.dp.toPx())
                1 -> Offset(5.dp.toPx(), 22.dp.toPx())
                else -> Offset(27.dp.toPx(), 22.dp.toPx())
            }
            drawCircle(colors.background, 5.dp.toPx(), point)
            drawCircle(color, 4.dp.toPx(), point)
        }
    }
}

@Composable
fun Initial(letter: String, fill: Color, ink: Color, modifier: Modifier = Modifier.size(40.dp)) {
    Box(modifier.background(fill, CircleShape).clearAndSetSemantics {}, Alignment.Center) {
        Text(letter, style = MaterialTheme.typography.titleSmall, color = ink)
    }
}

// Cover the full text column even when a bright part of the artwork sits behind it.
internal val landscapeInk = Color(0xFFE6224936)
internal val landscapeCaption = Color(0xFFF7D796)
internal val landscapeBody = Color(0xFFFFF9EF)
internal const val LANDSCAPE_TEXT_FRACTION = .59f

@Composable
internal fun landscapeShade(): Brush {
    val rtl = LocalLayoutDirection.current == LayoutDirection.Rtl
    return remember(rtl) {
        val clear = landscapeInk.copy(alpha = 0f)
        if (rtl) Brush.horizontalGradient(0f to clear, .24f to clear,
            (1f - LANDSCAPE_TEXT_FRACTION) to landscapeInk, 1f to landscapeInk)
        else Brush.horizontalGradient(0f to landscapeInk, LANDSCAPE_TEXT_FRACTION to landscapeInk,
            .76f to clear, 1f to clear)
    }
}

@Composable
fun Landscape(art: Int, caption: String, headline: String, detail: String) {
    val large = LocalDensity.current.fontScale > 1.25f
    Box(Modifier.fillMaxWidth().heightIn(min = 184.dp).clip(MaterialTheme.shapes.large)
        .background(Color(0xFF224936)).semantics(mergeDescendants = true) {}) {
        if (!large) {
            Image(painterResource(art), null, Modifier.matchParentSize(), contentScale = ContentScale.FillWidth,
                alignment = Alignment.BottomCenter)
            Box(Modifier.matchParentSize().background(landscapeShade()))
        }
        Column(Modifier.fillMaxWidth(if (large) 1f else LANDSCAPE_TEXT_FRACTION)
            .padding(start = 20.dp, end = if (large) 20.dp else 0.dp, top = 24.dp, bottom = 28.dp)) {
            Text(caption, color = landscapeCaption, style = MaterialTheme.typography.labelSmall)
            Spacer(Modifier.height(16.dp))
            Text(headline, Modifier.semantics { heading() }, color = landscapeBody, style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(8.dp))
            Text(detail, color = landscapeBody, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
fun PrimaryAction(label: String, onClick: () -> Unit) {
    MagneticButton(label, onClick, Modifier.fillMaxWidth())
}
