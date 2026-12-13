package dev.risecircle.shell.core.ui

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.*
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.platform.LocalDensity
import dev.risecircle.shell.R

// Design samples only. Never register as product destinations.
private enum class Sample { Today, Circle, Rankings }

@Composable
private fun Reference(page: Sample, dark: Boolean) = RiseTheme(dark) {
    val c = MaterialTheme.colorScheme
    val t = MaterialTheme.typography
    val i = page.ordinal
    Surface(Modifier.fillMaxSize(), color = c.background, contentColor = c.onBackground) {
        BoxWithConstraints(Modifier.safeDrawingPadding()) {
            val height = maxHeight
            Column(Modifier.verticalScroll(rememberScrollState()).heightIn(min = height)
                .padding(horizontal = 24.dp, vertical = 24.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircleMark()
                    Text("RiseCircle", Modifier.padding(start = 8.dp).weight(1f), c.primary, style = t.titleLarge)
                    Initial("A", c.primaryContainer, c.primary, Modifier.size(36.dp))
                }
                Spacer(Modifier.height(24.dp))
                Text(listOf("Today", "Morning Club", "Rankings")[i], Modifier.semantics { heading() },
                    style = t.headlineLarge)
                Spacer(Modifier.height(8.dp))
                Text(listOf("Sunday, 13 December", "Your circle  /  4 members", "Morning Club  /  7-13 Dec")[i],
                    color = c.onSurfaceVariant, style = t.bodyMedium)
                Spacer(Modifier.height(24.dp))
                Landscape(listOf(R.drawable.rise_day, R.drawable.rise_circle, R.drawable.rise_week)[i],
                    listOf("DAILY GOALS", "CIRCLE CHAT", "THIS WEEK")[i],
                    listOf("2 of 3", "3 friends", "2nd place")[i],
                    listOf("5-day streak", "In your corner", "Up 1 place")[i])
                Spacer(Modifier.height(28.dp))
                val large = LocalDensity.current.fontScale > 1.25f
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(listOf("Your goals", "Latest messages", "Weekly standings")[i],
                        Modifier.weight(1f).semantics { heading() }, style = t.headlineSmall)
                    if (i == 2 && !large) Text("Provisional", color = c.secondary, style = t.labelMedium)
                }
                Spacer(Modifier.height(8.dp))
                if (i == 2 && large) Text("Provisional", color = c.secondary)
                when (page) {
                    Sample.Today -> Goals()
                    Sample.Circle -> Friends()
                    Sample.Rankings -> Standings()
                }
                Spacer(Modifier.weight(1f))
                Text(listOf("5 minutes left on your walk.", "Shared with Morning Club.",
                    "Your screen time is unavailable.")[i],
                    Modifier.padding(vertical = 24.dp), c.onSurfaceVariant, style = t.bodySmall)
                PrimaryAction(listOf("Log a walk", "Open chat", "See my score breakdown")[i]) {}
                Spacer(Modifier.height(8.dp))
            }
        }
    }
}

@Composable
private fun Goals() {
    val c = MaterialTheme.colorScheme
    listOf("Evening walk", "Read", "Stretch").forEachIndexed { index, name ->
        val done = index > 0
        Row(Modifier.fillMaxWidth().heightIn(min = 68.dp).semantics(mergeDescendants = true) {
            stateDescription = if (done) "Complete" else "15 of 20 minutes"
        }, verticalAlignment = Alignment.CenterVertically) {
            Canvas(Modifier.size(28.dp)) {
                if (done) {
                    drawCircle(c.primary)
                    val mid = Offset(size.width*.44f, size.height*.65f)
                    drawLine(c.onPrimary, Offset(size.width*.27f, center.y), mid, 2.dp.toPx(), StrokeCap.Round)
                    drawLine(c.onPrimary, mid, Offset(size.width*.73f, size.height*.34f), 2.dp.toPx(), StrokeCap.Round)
                } else {
                    drawCircle(c.outlineVariant, style = Stroke(4.dp.toPx()))
                    drawArc(c.secondary, -90f, 270f, false, style = Stroke(4.dp.toPx()))
                }
            }
            Text(name, Modifier.padding(horizontal = 16.dp).weight(1f), style = MaterialTheme.typography.titleMedium)
            Text(listOf("15 of 20 min", "20 min", "10 min")[index], color = c.onSurfaceVariant,
                style = MaterialTheme.typography.bodyMedium)
        }
        if (index < 2) HorizontalDivider(Modifier.padding(start = 44.dp))
    }
}

@Composable
private fun Friends() {
    val c = MaterialTheme.colorScheme
    listOf("Mira", "Kabir", "Nina").forEachIndexed { i, name ->
        Row(Modifier.fillMaxWidth().heightIn(min = 68.dp).semantics(mergeDescendants = true) {},
            verticalAlignment = Alignment.CenterVertically) {
            Initial(name.take(1), listOf(Color(0xFFF6DBC9), Color(0xFFDFE9DB), Color(0xFFF7E4BA))[i],
                Color(0xFF443628))
            Column(Modifier.padding(start = 16.dp, top = 8.dp, bottom = 8.dp)) {
                Text(name, style = MaterialTheme.typography.titleSmall)
                Text(listOf("You\u2019ve got this, Aanya.", "My walk felt great today.", "Anyone up for a walk?")[i],
                    color = c.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
            }
        }
        if (i < 2) HorizontalDivider(Modifier.padding(start = 56.dp))
    }
}

@Composable
private fun Standings() {
    val c = MaterialTheme.colorScheme
    listOf("Mira", "Aanya (you)", "Kabir", "Nina").forEachIndexed { i, name ->
        Row(Modifier.fillMaxWidth().padding(vertical = 2.dp)
            .background(if (i == 1) c.primaryContainer else Color.Transparent, MaterialTheme.shapes.medium)
            .heightIn(min = 48.dp).padding(horizontal = 16.dp).semantics(mergeDescendants = true) {},
            verticalAlignment = Alignment.CenterVertically) {
            Text((i+1).toString(), color = c.primary, style = MaterialTheme.typography.titleSmall)
            Text(name, Modifier.weight(1f).padding(horizontal = 20.dp), style = MaterialTheme.typography.titleSmall)
            Text(listOf("165 pts", "150 pts", "140 pts", "115 pts")[i], style = MaterialTheme.typography.titleSmall)
        }
    }
}

@Preview(widthDp = 390, heightDp = 816, group = "Light")
@Composable private fun TodayLight() = Reference(Sample.Today, false)

@Preview(widthDp = 390, heightDp = 816, group = "Dark")
@Composable private fun TodayDark() = Reference(Sample.Today, true)

@Preview(widthDp = 390, heightDp = 816, group = "Light")
@Composable private fun CircleLight() = Reference(Sample.Circle, false)

@Preview(widthDp = 390, heightDp = 816, group = "Dark")
@Composable private fun CircleDark() = Reference(Sample.Circle, true)

@Preview(widthDp = 390, heightDp = 816, group = "Light")
@Composable private fun RankingsLight() = Reference(Sample.Rankings, false)

@Preview(widthDp = 390, heightDp = 816, group = "Dark")
@Composable private fun RankingsDark() = Reference(Sample.Rankings, true)
