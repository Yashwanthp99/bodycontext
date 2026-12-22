package app.bodycontext.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Side padding for screens that show section dots: leaves a lane on the right for the rail. */
val ScreenPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 12.dp)

/**
 * A dot per section on the right edge of a long list. The dot of the section you're reading stretches into
 * a pill, its name shows briefly while you scroll, and tapping a dot jumps there.
 *
 * [labels] has one entry per LazyColumn item: a name for items that are sections, null for the rest
 * (headers, notes). Items before the first section count as the first section.
 */
@Composable
fun BoxScope.SectionDots(state: LazyListState, labels: List<String?>) {
    val p = LocalPalette.current
    val scope = rememberCoroutineScope()
    val sections = remember(labels) { labels.withIndex().filter { it.value != null }.map { it.index to it.value!! } }
    val active by remember(sections) {
        derivedStateOf {
            val info = state.layoutInfo
            if (sections.isEmpty() || info.totalItemsCount != labels.size) return@derivedStateOf -1
            if (!state.canScrollForward && state.canScrollBackward) return@derivedStateOf sections.lastIndex
            // The item crossing a line a third of the way down the screen.
            val line = info.viewportStartOffset + (info.viewportEndOffset - info.viewportStartOffset) / 3
            val item = info.visibleItemsInfo.lastOrNull { it.offset <= line }?.index ?: state.firstVisibleItemIndex
            sections.indexOfLast { it.first <= item }.coerceAtLeast(0)
        }
    }
    val long by remember { derivedStateOf { state.canScrollForward || state.canScrollBackward } }
    if (sections.size < 3 || !long || active < 0) return

    // Show the section name while scrolling or right after a jump, then fade it away.
    var showLabel by remember { mutableStateOf(false) }
    var lastActive by remember { mutableStateOf(active) }
    LaunchedEffect(active, state.isScrollInProgress) {
        if (active != lastActive && state.isScrollInProgress) showLabel = true
        lastActive = active
        if (!state.isScrollInProgress) { delay(900); showLabel = false }
    }

    Row(Modifier.align(Alignment.CenterEnd), verticalAlignment = Alignment.CenterVertically) {
        AnimatedVisibility(showLabel, enter = fadeIn(), exit = fadeOut()) {
            Text(sections[active].second, color = MaterialTheme.colorScheme.surface, fontWeight = FontWeight.SemiBold,
                style = MaterialTheme.typography.labelMedium,
                modifier = Modifier.clip(RoundedCornerShape(50)).background(p.ink.copy(alpha = 0.92f)).padding(horizontal = 10.dp, vertical = 4.dp))
        }
        Column(Modifier.width(16.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
            sections.forEachIndexed { i, (itemIndex, label) ->
                val on = i == active
                val height by animateDpAsState(if (on) 18.dp else 6.dp, label = "dot")
                val color by animateColorAsState(if (on) p.accent else p.muted.copy(alpha = 0.45f), label = "dotColor")
                Box(
                    Modifier.size(16.dp, height + 10.dp)
                        .semantics { contentDescription = "Go to $label"; selected = on }
                        .clickable(remember { MutableInteractionSource() }, indication = null) {
                            showLabel = true
                            scope.launch { state.animateScrollToItem(itemIndex) }
                        },
                    contentAlignment = Alignment.Center,
                ) { Box(Modifier.size(6.dp, height).clip(RoundedCornerShape(3.dp)).background(color)) }
            }
        }
    }
}
