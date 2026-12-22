package app.bodycontext.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

/** Chart and status colours, the same roles as the web app: one accent, a reserved green for "hit", soft red for "over". */
@Immutable
data class Palette(
    val accent: Color, val good: Color, val over: Color, val ink: Color, val muted: Color,
    val track: Color, val overlay: Color, val surface2: Color, val empty: Color, val mixed: Color,
)

private val LightPalette = Palette(
    accent = Color(0xFF1F6FD1), good = Color(0xFF2E8B57), over = Color(0xFFD0605C), ink = Color(0xFF1B1B1B),
    muted = Color(0xFF6B6B6B), track = Color(0xFFE7E5E0), overlay = Color(0x210B0B0B), surface2 = Color(0xFFF3F2EE),
    empty = Color(0xFFDCDAD4), mixed = Color(0xFF9FD3B4),
)
private val DarkPalette = Palette(
    accent = Color(0xFF5B9BEA), good = Color(0xFF4CB57D), over = Color(0xFFE2736F), ink = Color(0xFFF0EFEC),
    muted = Color(0xFFA3A19C), track = Color(0xFF2F2F2D), overlay = Color(0x2CF0EFEC), surface2 = Color(0xFF232322),
    empty = Color(0xFF353533), mixed = Color(0xFF2F6B4A),
)

val LocalPalette = staticCompositionLocalOf { LightPalette }

@Composable
fun BodyContextTheme(content: @Composable () -> Unit) {
    val dark = isSystemInDarkTheme()
    val p = if (dark) DarkPalette else LightPalette
    val scheme = if (dark) darkColorScheme(
        primary = p.accent, onPrimary = Color.White, background = Color(0xFF161615), surface = Color(0xFF1C1C1B),
        surfaceVariant = p.surface2, onSurface = p.ink, onBackground = p.ink, outline = Color(0xFF3A3A38),
        surfaceContainer = Color(0xFF1C1C1B), surfaceContainerLow = Color(0xFF1C1C1B), secondaryContainer = Color(0xFF243A57),
        error = p.over,
    ) else lightColorScheme(
        primary = p.accent, onPrimary = Color.White, background = Color(0xFFF6F5F2), surface = Color.White,
        surfaceVariant = p.surface2, onSurface = p.ink, onBackground = p.ink, outline = Color(0xFFDDDBD5),
        surfaceContainer = Color.White, surfaceContainerLow = Color.White, secondaryContainer = Color(0xFFDCE8F8),
        error = p.over,
    )
    CompositionLocalProvider(LocalPalette provides p) {
        MaterialTheme(colorScheme = scheme, content = content)
    }
}
