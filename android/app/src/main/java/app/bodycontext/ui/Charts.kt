package app.bodycontext.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.bodycontext.data.DailyRow
import app.bodycontext.data.Goal
import app.bodycontext.data.Logic
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle as JTextStyle
import java.util.Locale
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.pow

data class Series(val label: String, val values: List<Double?>, val color: Color, val line: Boolean = false,
                  val colors: List<Color>? = null)

private fun niceStep(range: Double, ticks: Int = 4): Double {
    if (range <= 0) return 1.0
    val raw = range / ticks
    val mag = 10.0.pow(floor(log10(raw)))
    return listOf(1.0, 2.0, 2.5, 5.0, 10.0).map { it * mag }.first { it >= raw }
}

/**
 * Bars and/or lines on ONE axis, with an optional target band drawn over the bars.
 * Tap a column to read its values. [zero] draws a dashed baseline (used for "change since" charts).
 */
@Composable
fun TrendChart(labels: List<String>, series: List<Series>, bandLo: Double? = null, bandHi: Double? = null,
               unit: String = "", zero: Boolean = false, fromZero: Boolean = true, height: Int = 200,
               detail: (Int) -> String = { i -> labels[i] }) {
    val p = LocalPalette.current
    val measurer = rememberTextMeasurer()
    var picked by remember(labels) { mutableStateOf<Int?>(null) }
    val all = series.flatMap { it.values.filterNotNull() } + listOfNotNull(bandLo, bandHi)
    if (labels.isEmpty() || all.isEmpty()) {
        Box(Modifier.fillMaxWidth().height(80.dp), contentAlignment = Alignment.Center) { Muted("No data in this range yet") }
        return
    }
    val rawMin = if (fromZero && !zero) 0.0 else all.min().coerceAtMost(if (zero) 0.0 else Double.MAX_VALUE)
    val rawMax = all.max().coerceAtLeast(if (zero) 0.0 else -Double.MAX_VALUE)
    val step = niceStep((rawMax - rawMin).coerceAtLeast(1e-6))
    val yMin = floor(rawMin / step) * step
    val yMax = max(ceil(rawMax / step) * step, yMin + step)
    val labelStyle = TextStyle(fontSize = 10.sp, color = p.muted)
    Column {
        Box(Modifier.fillMaxWidth().height(18.dp)) {
            picked?.let { Text(detail(it), fontSize = 12.sp, fontWeight = FontWeight.SemiBold, maxLines = 1) }
        }
        Canvas(Modifier.fillMaxWidth().height(height.dp).pointerInput(labels) {
            detectTapGestures { pos ->
                val left = 40.dp.toPx()
                val w = (size.width - left) / labels.size
                val i = ((pos.x - left) / w).toInt()
                picked = if (i in labels.indices && i != picked) i else null
            }
        }) {
            val left = 40.dp.toPx(); val bottom = 18.dp.toPx(); val top = 4.dp.toPx()
            val plotW = size.width - left; val plotH = size.height - bottom - top
            fun y(v: Double) = top + plotH * (1 - ((v - yMin) / (yMax - yMin))).toFloat()
            val colW = plotW / labels.size
            // grid + y labels
            var tick = yMin
            while (tick <= yMax + step / 2) {
                val yy = y(tick)
                drawLine(p.track, Offset(left, yy), Offset(size.width, yy), 1f)
                val t = measurer.measure(Logic.fmt(tick, if (step < 1) 1 else 0), labelStyle)
                drawText(t, topLeft = Offset(left - t.size.width - 6.dp.toPx(), yy - t.size.height / 2))
                tick += step
            }
            if (picked != null) drawRect(p.overlay.copy(alpha = 0.08f), Offset(left + colW * picked!!, top), Size(colW, plotH))
            // bars
            val bars = series.filter { !it.line }
            val gap = (colW * 0.22f).coerceAtLeast(2f)
            val barW = ((colW - gap) / max(1, bars.size)).coerceAtMost(28.dp.toPx())
            bars.forEachIndexed { bi, s ->
                s.values.forEachIndexed { i, v ->
                    if (v == null) return@forEachIndexed
                    val x = left + colW * i + (colW - barW * bars.size) / 2 + barW * bi
                    val y0 = y(max(yMin, 0.0)); val y1 = y(v)
                    val color = s.colors?.getOrNull(i) ?: s.color
                    drawRoundRect(color, Offset(x + 1f, minOf(y0, y1)), Size(barW - 2f, kotlin.math.abs(y0 - y1).coerceAtLeast(2f)),
                        CornerRadius(3.dp.toPx()))
                }
            }
            // target band OVER the bars
            if (bandLo != null || bandHi != null) {
                val ya = y(bandHi ?: bandLo!!); val yb = y(bandLo ?: bandHi!!)
                drawRect(p.overlay, Offset(left, ya), Size(plotW, (yb - ya).coerceAtLeast(3f)))
                val dash = PathEffect.dashPathEffect(floatArrayOf(8f, 6f))
                listOf(ya, yb).distinct().forEach { drawLine(p.ink, Offset(left, it), Offset(size.width, it), 2f, pathEffect = dash) }
            }
            if (zero) drawLine(p.ink, Offset(left, y(0.0)), Offset(size.width, y(0.0)), 2f, pathEffect = PathEffect.dashPathEffect(floatArrayOf(8f, 6f)))
            // lines
            series.filter { it.line }.forEach { s ->
                val path = Path(); var started = false
                s.values.forEachIndexed { i, v ->
                    if (v == null) return@forEachIndexed
                    val pt = Offset(left + colW * i + colW / 2, y(v))
                    if (!started) { path.moveTo(pt.x, pt.y); started = true } else path.lineTo(pt.x, pt.y)
                }
                drawPath(path, s.color, style = Stroke(2.dp.toPx()))
                s.values.forEachIndexed { i, v ->
                    if (v != null) drawCircle(s.color, 3.5.dp.toPx(), Offset(left + colW * i + colW / 2, y(v)))
                }
            }
            // x labels: about 5, evenly spaced
            val every = max(1, ceil(labels.size / 5.0).toInt())
            labels.forEachIndexed { i, l ->
                if (i % every != 0 && i != labels.lastIndex) return@forEachIndexed
                if (i != labels.lastIndex && labels.lastIndex - i < every / 2.0) return@forEachIndexed
                val t = measurer.measure(l, labelStyle)
                val cx = left + colW * i + colW / 2
                drawText(t, topLeft = Offset((cx - t.size.width / 2).coerceIn(left - 8f, size.width - t.size.width), size.height - t.size.height))
            }
        }
        Row(Modifier.padding(top = 8.dp)) {
            series.forEach { LegendKey(it.color, it.label, line = it.line) }
            if (bandLo != null || bandHi != null) LegendKey(p.ink, "Target" + if (unit.isNotEmpty()) " ($unit)" else "", band = true)
        }
    }
}

/** Month grids (newest first): grey = missed, light green = hit one, green = hit. */
@Composable
fun ConsistencyCalendar(daily: List<DailyRow>, metric: String, goal: Goal, stepsGoal: Double, wu: String) {
    val p = LocalPalette.current
    var picked by remember(daily, metric) { mutableStateOf<DailyRow?>(null) }
    val byDate = daily.associateBy { it.date }
    val months = daily.map { it.date.substring(0, 7) }.distinct().sortedDescending()
    val statuses = daily.map { Logic.dayStatus(it, metric, goal, stepsGoal) }
    val tracked = statuses.count { it != null }
    val hits = statuses.count { it == 2 }
    Column {
        Text(if (tracked == 0) "No tracked days in this range" else "$hits of $tracked tracked days hit" +
            (if (metric == "both") " both" else ""), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
        Row(Modifier.padding(vertical = 8.dp)) {
            LegendKey(p.good, if (metric == "both") "Both" else "Hit")
            if (metric == "both") LegendKey(p.mixed, "One")
            LegendKey(p.empty, "Missed")
            LegendKey(Color.Transparent, "Blank = no data")
        }
        val first = DayOfWeekLabels()
        months.forEach { ym ->
            val start = LocalDate.parse("$ym-01")
            Text(start.format(DateTimeFormatter.ofPattern("MMMM yyyy", Locale.getDefault())), fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold, color = p.muted, modifier = Modifier.padding(top = 8.dp, bottom = 4.dp))
            Row(Modifier.fillMaxWidth()) { first.forEach { Text(it, Modifier.weight(1f), fontSize = 10.sp, color = p.muted) } }
            val lead = start.dayOfWeek.value - 1
            val length = start.lengthOfMonth()
            val cells = (0 until lead).map { null } + (1..length).map { start.withDayOfMonth(it).toString() }
            cells.chunked(7).forEach { week ->
                Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    (0 until 7).forEach { c ->
                        val iso = week.getOrNull(c)
                        val row = iso?.let { byDate[it] }
                        val s = row?.let { Logic.dayStatus(it, metric, goal, stepsGoal) }
                        val color = when (s) { 2 -> p.good; 1 -> p.mixed; 0 -> p.empty; else -> Color.Transparent }
                        Box(Modifier.weight(1f).aspectRatio(1f).clip(RoundedCornerShape(5.dp)).background(color)
                            .then(if (row != null) Modifier.clickable { picked = row } else Modifier),
                            contentAlignment = Alignment.Center) {
                            if (iso != null) Text(iso.takeLast(2).trimStart('0'), fontSize = 10.sp,
                                color = if (s == 2) Color.White else if (row == null) p.muted.copy(alpha = 0.5f) else p.ink)
                        }
                    }
                }
            }
        }
        picked?.let { r ->
            Spacer(Modifier.height(8.dp))
            val parts = mutableListOf<String>()
            if (r.food_log_complete && r.intake_kcal != null) parts += listOf("${Logic.fmt(r.intake_kcal)} kcal", "${Logic.fmt(r.protein_g)} g protein")
            else parts += "food log not finished"
            r.steps?.let { parts += "${Logic.fmt(it)} steps" }
            r.weight_kg?.let { parts += "${Logic.fmt1(Logic.fromKg(it, wu))} $wu" }
            Text("${Logic.shortDate(r.date)}: ${parts.joinToString(" · ")}", fontSize = 13.sp)
        }
    }
}

@Composable
private fun DayOfWeekLabels(): List<String> =
    java.time.DayOfWeek.entries.map { it.getDisplayName(JTextStyle.NARROW, Locale.getDefault()) }
