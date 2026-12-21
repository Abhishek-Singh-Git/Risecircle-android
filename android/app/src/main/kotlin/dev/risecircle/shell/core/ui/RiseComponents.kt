package dev.risecircle.shell.core.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.*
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
import androidx.compose.ui.semantics.*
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

@Composable
fun Landscape(art: Int, caption: String, headline: String, detail: String) {
    val large = LocalDensity.current.fontScale > 1.25f
    Box(Modifier.fillMaxWidth().heightIn(min = 184.dp).clip(MaterialTheme.shapes.large)
        .background(Color(0xFF224936)).semantics(mergeDescendants = true) {}) {
        if (!large) {
            Image(painterResource(art), null, Modifier.matchParentSize(), contentScale = ContentScale.FillWidth,
                alignment = Alignment.BottomCenter)
            val shade = remember {
                Brush.horizontalGradient(0f to Color(0x66224936), .56f to Color(0x99224936),
                    .72f to Color.Transparent)
            }
            Box(Modifier.matchParentSize().background(shade))
        }
        Column(Modifier.fillMaxWidth(if (large) 1f else .59f)
            .padding(start = 20.dp, end = if (large) 20.dp else 0.dp, top = 24.dp, bottom = 28.dp)) {
            Text(caption, color = Color(0xFFF7D796), style = MaterialTheme.typography.labelSmall)
            Spacer(Modifier.height(16.dp))
            Text(headline, Modifier.semantics { heading() }, color = Color(0xFFFFF9EF), style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(8.dp))
            Text(detail, color = Color(0xFFFFF9EF), style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
fun PrimaryAction(label: String, onClick: () -> Unit) {
    MagneticButton(label, onClick, Modifier.fillMaxWidth())
}
