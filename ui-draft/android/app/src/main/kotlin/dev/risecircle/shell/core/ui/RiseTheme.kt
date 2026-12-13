package dev.risecircle.shell.core.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.*
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.risecircle.shell.R

private val serif = FontFamily(Font(R.font.fraunces_600, FontWeight.SemiBold))
private val sans = FontFamily(Font(R.font.dmsans_400), Font(R.font.dmsans_600, FontWeight.SemiBold))

private fun style(size: Int, height: Int, heading: Boolean, bold: Boolean) = TextStyle(
    fontFamily = if (heading) serif else sans,
    fontWeight = if (bold) FontWeight.SemiBold else FontWeight.Normal,
    fontSize = size.sp, lineHeight = height.sp
)

private val type = Typography(
    displayLarge = style(48, 56, true, true),
    displayMedium = style(40, 48, true, true),
    displaySmall = style(36, 44, true, true),
    headlineLarge = style(36, 44, true, true),
    headlineMedium = style(32, 40, true, true),
    headlineSmall = style(24, 32, true, true),
    titleLarge = style(21, 28, true, true),
    titleMedium = style(17, 24, false, true),
    titleSmall = style(16, 24, false, true),
    bodyLarge = style(16, 24, false, false),
    bodyMedium = style(15, 22, false, false),
    bodySmall = style(14, 20, false, false),
    labelLarge = style(16, 24, false, true),
    labelMedium = style(14, 20, false, true),
    labelSmall = style(12, 16, false, true)
)

internal val amber = Color(0xFFE0A43A)

private fun palette(dark: Boolean): ColorScheme {
    fun pair(day: Long, night: Long) = Color(if (dark) night else day)
    val paper = pair(0xFFFAF6EF, 0xFF171613)
    val panel = pair(0xFFFFFFFF, 0xFF22201C)
    val ink = pair(0xFF23211E, 0xFFF2EDE4)
    val muted = pair(0xFF6B655C, 0xFFC8BFB2)
    val green = pair(0xFF2F5D46, 0xFF8FC3A3)
    val clay = pair(0xFFB4532A, 0xFFE8956B)
    val error = pair(0xFFA63D40, 0xFFFFB3B4)
    val onColor = pair(0xFFFFFFFF, 0xFF171613)
    val sage = pair(0xFFE0E9DD, 0xFF283C31)
    val peach = pair(0xFFF6DBC9, 0xFF48291C)
    val gold = pair(0xFFF7E4BA, 0xFF463317)
    val sand = pair(0xFFF1EAE0, 0xFF302D27)
    return lightColorScheme(
        primary = green, onPrimary = onColor, primaryContainer = sage, onPrimaryContainer = ink,
        secondary = clay, onSecondary = onColor, secondaryContainer = peach, onSecondaryContainer = ink,
        tertiary = pair(0xFF76500E, 0xFFE0A43A), onTertiary = onColor,
        tertiaryContainer = gold, onTertiaryContainer = ink,
        error = error, onError = onColor, errorContainer = pair(0xFFFFDAD8, 0xFF582629),
        onErrorContainer = ink, background = paper, onBackground = ink,
        surface = panel, onSurface = ink, surfaceVariant = sand, onSurfaceVariant = muted,
        surfaceTint = green, outline = muted, outlineVariant = pair(0xFFDFD9D0, 0xFF423F38),
        inverseSurface = ink, inverseOnSurface = paper, inversePrimary = pair(0xFF8FC3A3, 0xFF2F5D46),
        scrim = Color(0xFF171613), surfaceBright = pair(0xFFFFFFFF, 0xFF39352F),
        surfaceDim = pair(0xFFE3DDD4, 0xFF131210), surfaceContainerLowest = paper,
        surfaceContainerLow = panel, surfaceContainer = sand,
        surfaceContainerHigh = pair(0xFFEDE5DA, 0xFF37322D),
        surfaceContainerHighest = pair(0xFFE6DED2, 0xFF413C34),
        primaryFixed = Color(0xFFE0E9DD), primaryFixedDim = Color(0xFF8FC3A3),
        onPrimaryFixed = Color(0xFF171613), onPrimaryFixedVariant = Color(0xFF193728),
        secondaryFixed = Color(0xFFF6DBC9), secondaryFixedDim = Color(0xFFE8956B),
        onSecondaryFixed = Color(0xFF171613), onSecondaryFixedVariant = Color(0xFF48291C),
        tertiaryFixed = Color(0xFFF7E4BA), tertiaryFixedDim = amber,
        onTertiaryFixed = Color(0xFF171613), onTertiaryFixedVariant = Color(0xFF463317)
    )
}

private val light = palette(false)
private val night = palette(true)
private val corners = Shapes(
    RoundedCornerShape(4.dp), RoundedCornerShape(8.dp), RoundedCornerShape(16.dp),
    RoundedCornerShape(24.dp), RoundedCornerShape(32.dp)
)

@Composable
fun RiseTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (dark) night else light, shapes = corners, typography = type, content = content)
}
