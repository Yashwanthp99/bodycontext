package app.bodycontext.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.bodycontext.data.Logic

@Composable
fun SectionCard(modifier: Modifier = Modifier, title: String? = null, trailing: (@Composable () -> Unit)? = null,
                content: @Composable ColumnScope.() -> Unit) {
    Card(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(18.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline.copy(alpha = 0.6f)),
    ) {
        Column(Modifier.padding(16.dp)) {
            if (title != null || trailing != null) {
                Row(Modifier.fillMaxWidth().padding(bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    if (title != null) Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.weight(1f))
                    trailing?.invoke()
                }
            }
            content()
        }
    }
}

@Composable
fun Muted(text: String, modifier: Modifier = Modifier, maxLines: Int = Int.MAX_VALUE) =
    Text(text, modifier = modifier, style = MaterialTheme.typography.bodySmall, color = LocalPalette.current.muted,
        maxLines = maxLines, overflow = TextOverflow.Ellipsis)

/** Progress bar with the target range drawn ON TOP of the fill so it stays visible once you pass it. */
@Composable
fun Meter(label: String, value: Double, lo: Double?, hi: Double?, scale: Double, unit: String, overIsBad: Boolean) {
    val p = LocalPalette.current
    val inRange = (lo == null || value >= lo) && (hi == null || value <= hi)
    val over = hi != null && value > hi
    // Calories: green in range, red over. Protein/steps: green once the minimum is reached, even above the goal.
    val reached = lo != null && value >= lo && (!over || !overIsBad)
    val fill = when { over && overIsBad -> p.over; reached -> p.good; else -> p.accent }
    val target = when {
        lo != null && hi != null && lo != hi -> "${Logic.fmt(lo)}–${Logic.fmt(hi)}"
        hi != null -> Logic.fmt(hi)
        lo != null -> Logic.fmt(lo)
        else -> null
    }
    val status = when {
        lo == null && hi == null -> ""
        over && overIsBad -> "${Logic.fmt(value - hi!!)} over"
        inRange -> "in range"
        lo != null && value < lo -> "${Logic.fmt(lo - value)} to go"
        else -> "above goal"
    }
    Column(Modifier.fillMaxWidth().padding(vertical = 6.dp).semantics(mergeDescendants = true) {
        contentDescription = "$label ${Logic.fmt(value)} $unit" + (target?.let { ", target $it $unit, $status" } ?: "")
    }) {
        Row(verticalAlignment = Alignment.Bottom) {
            Text(label, style = MaterialTheme.typography.labelLarge, color = p.muted, modifier = Modifier.weight(1f))
            Text(Logic.fmt(value), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
            Text(" " + (target?.let { "/ $it " } ?: "") + unit, style = MaterialTheme.typography.bodyMedium, color = p.muted,
                modifier = Modifier.padding(bottom = 2.dp))
        }
        Spacer(Modifier.height(6.dp))
        Canvas(Modifier.fillMaxWidth().height(14.dp)) {
            val r = CornerRadius(size.height / 2)
            drawRoundRect(p.track, cornerRadius = r)
            val f = (value / scale).coerceIn(0.0, 1.0).toFloat()
            if (f > 0f) drawRoundRect(fill, size = Size(size.width * f, size.height), cornerRadius = r)
            if (lo != null || hi != null) {
                val x0 = (((lo ?: hi)!! / scale).coerceIn(0.0, 1.0) * size.width).toFloat()
                val x1 = (((hi ?: lo)!! / scale).coerceIn(0.0, 1.0) * size.width).toFloat()
                drawRect(p.overlay, topLeft = Offset(x0, 0f), size = Size((x1 - x0).coerceAtLeast(3f), size.height))
                val dash = PathEffect.dashPathEffect(floatArrayOf(4f, 4f))
                for (x in listOf(x0, x1).distinct()) drawLine(p.ink, Offset(x, -2f), Offset(x, size.height + 2f), 2.5f, pathEffect = dash)
            }
        }
        if (status.isNotEmpty()) Muted(status, Modifier.padding(top = 4.dp))
    }
}

@Composable
fun Segments(options: List<Pair<String, String>>, selected: String?, onSelect: (String) -> Unit, modifier: Modifier = Modifier) {
    SingleChoiceSegmentedButtonRow(modifier) {
        options.forEachIndexed { i, (key, label) ->
            SegmentedButton(selected = key == selected, onClick = { onSelect(key) },
                shape = SegmentedButtonDefaults.itemShape(i, options.size), icon = {},
                label = { Text(label, maxLines = 1, style = MaterialTheme.typography.labelMedium) })
        }
    }
}

@Composable
fun LegendKey(color: Color, label: String, line: Boolean = false, band: Boolean = false) {
    val p = LocalPalette.current
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(end = 14.dp)) {
        Canvas(Modifier.size(width = 18.dp, height = 12.dp)) {
            when {
                band -> {
                    drawRect(p.overlay)
                    val dash = PathEffect.dashPathEffect(floatArrayOf(3f, 3f))
                    drawLine(p.ink, Offset(0f, 0f), Offset(size.width, 0f), 2f, pathEffect = dash)
                    drawLine(p.ink, Offset(0f, size.height), Offset(size.width, size.height), 2f, pathEffect = dash)
                }
                line -> {
                    drawLine(color, Offset(0f, size.height / 2), Offset(size.width, size.height / 2), 5f)
                    drawCircle(color, 4.5f, Offset(size.width / 2, size.height / 2))
                }
                else -> drawRoundRect(color, cornerRadius = CornerRadius(3f))
            }
        }
        Spacer(Modifier.width(6.dp))
        Text(label, fontSize = 12.sp, color = p.muted)
    }
}

@Composable
fun Pill(text: String, color: Color = LocalPalette.current.accent) {
    Box(Modifier.clip(RoundedCornerShape(50)).background(color.copy(alpha = 0.14f)).padding(horizontal = 8.dp, vertical = 2.dp)) {
        Text(text, fontSize = 11.sp, color = color, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
fun StatTile(label: String, value: String, unit: String, note: String?, noteGood: Boolean = false, modifier: Modifier = Modifier) {
    val p = LocalPalette.current
    Column(modifier.clip(RoundedCornerShape(12.dp)).background(p.surface2).padding(10.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(label, fontSize = 11.sp, color = p.muted, fontWeight = FontWeight.SemiBold, maxLines = 1)
        Row(verticalAlignment = Alignment.Bottom) {
            Text(value, fontSize = 20.sp, fontWeight = FontWeight.Bold, maxLines = 1)
            if (value != "—") Text(unit, fontSize = 12.sp, color = p.muted, modifier = Modifier.padding(start = 2.dp, bottom = 3.dp), maxLines = 1)
        }
        if (note != null) Text(note, fontSize = 11.sp, lineHeight = 14.sp, color = if (noteGood) p.good else p.muted,
            fontWeight = if (noteGood) FontWeight.SemiBold else FontWeight.Normal)
    }
}
