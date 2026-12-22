package app.bodycontext.ui

import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Animatable
import androidx.compose.ui.draw.rotate
import androidx.compose.runtime.setValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateOf
import androidx.compose.material3.Icon
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.Icons
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.clickable
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.fadeOut
import androidx.compose.animation.fadeIn
import androidx.compose.animation.expandVertically
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.background
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.isSystemInDarkTheme
import app.bodycontext.AppModel
import app.bodycontext.data.FoodItem
import app.bodycontext.data.Logic

/** One meal's share of the day. */
private class MealPart(val name: String, val color: Color, val items: List<FoodItem>) {
    fun sum(pick: (FoodItem) -> Double?) = items.sumOf { pick(it) ?: 0.0 }
}

private val KNOWN_MEALS = app.bodycontext.data.Logic.MEALS

/** Fixed colour per meal so Breakfast is always the same amber, on every strip and every day. */
@Composable
private fun mealColors(): List<Color> = if (isSystemInDarkTheme())
    // Breakfast, Brunch, Morning snack, Lunch, Evening snack, Dinner, Night snack, other
    listOf(Color(0xFFF0B04A), Color(0xFFF08A6C), Color(0xFFD4C25A), Color(0xFFA08BEA), Color(0xFFE883B0), Color(0xFF4FC0D0), Color(0xFF9AA8BC), Color(0xFFA9A7A0))
else
    listOf(Color(0xFFD9911C), Color(0xFFDD6B47), Color(0xFFA8961C), Color(0xFF7A5CCF), Color(0xFFD0578F), Color(0xFF1E95A8), Color(0xFF5F6F86), Color(0xFF8C8A84))

@Composable
private fun mealParts(entries: List<FoodItem>): List<MealPart> {
    val colors = mealColors()
    val eaten = entries.filter { it.status == null || it.status == "Consumed" }
    val byMeal = eaten.groupBy { it.meal?.trim().orEmpty().ifBlank { "Other" } }
    // Known meals first in day order, then any custom meal names in the order they were logged.
    val names = KNOWN_MEALS.filter { known -> byMeal.keys.any { it.equals(known, true) } }
        .map { known -> byMeal.keys.first { it.equals(known, true) } } +
        byMeal.keys.filter { name -> KNOWN_MEALS.none { it.equals(name, true) } }
    var extra = KNOWN_MEALS.size
    return names.map { name ->
        val known = KNOWN_MEALS.indexOfFirst { it.equals(name, true) }
        val color = if (known >= 0) colors[known] else colors[minOf(extra++, colors.lastIndex)]
        MealPart(name, color, byMeal.getValue(name))
    }
}

@Composable
fun SummaryScreen(model: AppModel) {
    val day by model.day.collectAsState()
    val p = LocalPalette.current
    val listState = rememberLazyListState()
    val parts = mealParts(day?.entries.orEmpty())
    val goal = day?.goal ?: model.settings.goal
    val isToday = model.activeDate == model.todayIso
    // Which meals are opened in "By meal"; starts closed again when you switch days.
    var expanded by remember(model.activeDate) { mutableStateOf(setOf<String>()) }
    fun total(pick: (FoodItem) -> Double?) = parts.sumOf { it.sum(pick) }
    val kcal = total { it.kcal }
    val protein = total { it.protein_g }
    val carbs = total { it.carbs_g }
    val fat = total { it.fat_g }
    val fiber = total { it.fiber_g }

    Box(Modifier.fillMaxSize()) {
        LazyColumn(state = listState, contentPadding = ScreenPadding, verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item { DateBar(model) }
            item {
                SectionCard(title = "By meal") {
                    if (parts.isEmpty()) Muted("Nothing logged for this day yet. Add food on the Log tab and it's broken down here.")
                    else MealDonut(parts, kcal, model.activeDate)
                    parts.forEachIndexed { i, m ->
                        val open = m.name in expanded
                        MealRow(m, kcal, open) { expanded = if (open) expanded - m.name else expanded + m.name }
                        if (i < parts.lastIndex) HorizontalDivider()
                    }
                }
            }
            item {
                SectionCard {
                    Meter("Calories", kcal, goal.kcal_min, goal.kcal_max, maxOf((goal.kcal_max ?: 2500.0) * 1.25, kcal * 1.05), "kcal", overIsBad = true)
                    MealStrip(parts, kcal, "kcal") { it.kcal }
                }
            }
            item {
                SectionCard {
                    Meter("Protein", protein, goal.protein_g_min, goal.protein_g_per_day, maxOf(200.0, protein * 1.05), "g", overIsBad = false)
                    MealStrip(parts, protein, "g") { it.protein_g }
                }
            }
            item {
                SectionCard(title = "Carbs, fat & fiber") {
                    val energy = protein * 4 + carbs * 4 + fat * 9
                    MacroBlock("Carbs", carbs, energy.takeIf { it > 0 }?.let { carbs * 4 / it }, parts) { it.carbs_g }
                    MacroBlock("Fat", fat, energy.takeIf { it > 0 }?.let { fat * 9 / it }, parts) { it.fat_g }
                    MacroBlock("Fiber", fiber, null, parts) { it.fiber_g }
                    if (energy > 0) Muted("Share of calories: protein ${Logic.fmt(protein * 4 / energy * 100)}% · carbs ${Logic.fmt(carbs * 4 / energy * 100)}% · fat ${Logic.fmt(fat * 9 / energy * 100)}%",
                        Modifier.padding(top = 4.dp))
                }
            }
            item {
                SectionCard(title = "Activity") {
                    val d = day
                    val stepsTarget = goal.steps_per_day ?: 10000.0
                    if (d?.steps != null) Meter("Steps", d.steps, stepsTarget, stepsTarget, maxOf(stepsTarget * 1.3, d.steps * 1.05), "steps", overIsBad = false)
                    if (d?.burn != null) {
                        val label = if (isToday) "Fitbit burn so far" else "Fitbit burn"
                        Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            StatTile("Eaten", Logic.fmt(kcal), "kcal", null, modifier = Modifier.weight(1f))
                            StatTile(label, Logic.fmt(d.burn), "kcal", null, modifier = Modifier.weight(1f))
                            StatTile("Balance", Logic.signed(kcal - d.burn, 0), "kcal", if (kcal > d.burn) "ate more" else "deficit", modifier = Modifier.weight(1f))
                        }
                        if (isToday) Muted("Today's burn keeps rising until midnight, so the balance is only final tomorrow.", Modifier.padding(top = 6.dp))
                    }
                    d?.sleep_hours?.let { Muted("Sleep: ${Logic.fmt1(it)} h", Modifier.padding(top = 6.dp)) }
                    if (d?.steps == null && d?.burn == null) Muted("No Fitbit data for this day yet. Connect or sync Fitbit in Settings (gear icon, top right).")
                }
            }
        }
        SectionDots(listState, listOf(null, "By meal", "Calories", "Protein", "Carbs, fat & fiber", "Activity"))
    }
}

/** One ring for the day's calories, a slice per meal (same colours as the strips), total in the middle. It draws itself in on each new day. */
@Composable
private fun MealDonut(parts: List<MealPart>, total: Double, date: String) {
    val p = LocalPalette.current
    val values = parts.map { it to it.sum { f -> f.kcal } }.filter { it.second > 0 }
    if (total <= 0 || values.isEmpty()) return
    val grow = remember(date) { Animatable(0f) }
    LaunchedEffect(date) { grow.animateTo(1f, tween(700, easing = FastOutSlowInEasing)) }
    Box(Modifier.fillMaxWidth().padding(top = 4.dp, bottom = 12.dp), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(156.dp).semantics {
            contentDescription = "Calories by meal: " + values.joinToString { (m, v) -> "${m.name} ${Logic.fmt(v / total * 100)} percent" }
        }) {
            val stroke = 22.dp.toPx()
            val inset = stroke / 2
            val arcSize = Size(size.width - stroke, size.height - stroke)
            // Background track, then slices separated by a small gap.
            drawArc(p.track, 0f, 360f, false, Offset(inset, inset), arcSize, style = Stroke(stroke))
            val gap = if (values.size > 1) 2.5f else 0f
            var start = -90f
            values.forEach { (m, v) ->
                val sweep = (v / total * 360f).toFloat()
                val shown = ((sweep - gap) * grow.value).coerceAtLeast(0.5f)
                drawArc(m.color, start + gap / 2, shown, false, Offset(inset, inset), arcSize, style = Stroke(stroke))
                start += sweep
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(Logic.fmt(total), style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            Text("kcal eaten", fontSize = 12.sp, color = p.muted)
        }
    }
}

/** A meal line that opens with a push-down animation to list what was eaten, and closes on a second tap. */
@Composable
private fun MealRow(m: MealPart, dayKcal: Double, open: Boolean, onToggle: () -> Unit) {
    val p = LocalPalette.current
    val mk = m.sum { it.kcal }
    val turn by animateFloatAsState(if (open) 180f else 0f, tween(250), label = "chevron")
    Column(Modifier.fillMaxWidth().animateContentSize(tween(250))) {
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
            .clickable(onClickLabel = if (open) "Hide items" else "Show items", onClick = onToggle)
            .padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Dot(m.color, 12.dp)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(m.name, fontWeight = FontWeight.SemiBold)
                Muted("${m.items.size} item${if (m.items.size == 1) "" else "s"}" +
                    (if (dayKcal > 0) " · ${Logic.fmt(mk / dayKcal * 100)}% of calories" else ""))
            }
            Column(horizontalAlignment = Alignment.End) {
                Text("${Logic.fmt(mk)} kcal", fontWeight = FontWeight.SemiBold)
                Muted("${Logic.fmt(m.sum { it.protein_g })} g protein")
            }
            Icon(Icons.Default.KeyboardArrowDown, null, Modifier.padding(start = 4.dp).size(22.dp).rotate(turn), tint = p.muted)
        }
        AnimatedVisibility(open, enter = expandVertically(tween(250)) + fadeIn(tween(250)),
            exit = shrinkVertically(tween(200)) + fadeOut(tween(150))) {
            Column(Modifier.fillMaxWidth().padding(start = 22.dp, bottom = 8.dp).clip(RoundedCornerShape(10.dp)).background(p.surface2)
                .padding(horizontal = 12.dp, vertical = 4.dp)) {
                m.items.forEachIndexed { j, item ->
                    Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(item.food, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                            item.quantity?.takeIf { it.isNotBlank() }?.let { Muted(it, maxLines = 1) }
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text("${Logic.fmt(item.kcal)} kcal", fontSize = 13.sp)
                            Muted("${Logic.fmt1(item.protein_g)} g P")
                        }
                    }
                    if (j < m.items.lastIndex) HorizontalDivider(color = p.track)
                }
            }
        }
    }
}

@Composable
private fun Dot(color: Color, size: androidx.compose.ui.unit.Dp = 8.dp) =
    Box(Modifier.size(size).clip(CircleShape).background(color))

/** A thin bar split by meal, with the amounts written underneath (colour is never the only cue). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MealStrip(parts: List<MealPart>, total: Double, unit: String, pick: (FoodItem) -> Double?) {
    val p = LocalPalette.current
    val values = parts.map { it to it.sum(pick) }.filter { it.second > 0 }
    if (total <= 0 || values.isEmpty()) return
    Canvas(Modifier.fillMaxWidth().padding(top = 2.dp).height(10.dp).semantics {
        contentDescription = "By meal: " + values.joinToString { (m, v) -> "${m.name} ${Logic.fmt(v)} $unit" }
    }) {
        val gap = 2.dp.toPx()
        val usable = size.width - gap * (values.size - 1)
        var x = 0f
        values.forEach { (m, v) ->
            val w = (usable * (v / total)).toFloat().coerceAtLeast(2f)
            drawRoundRect(m.color, Offset(x, 0f), Size(w, size.height), CornerRadius(3.dp.toPx()))
            x += w + gap
        }
    }
    FlowRow(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        values.forEach { (m, v) ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Dot(m.color)
                Spacer(Modifier.width(4.dp))
                Text("${m.name} ${Logic.fmt(v / total * 100)}%", fontSize = 12.sp, color = p.muted)
            }
        }
    }
}

@Composable
private fun MacroBlock(label: String, grams: Double, energyShare: Double?, parts: List<MealPart>, pick: (FoodItem) -> Double?) {
    val p = LocalPalette.current
    Column(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
        Row(verticalAlignment = Alignment.Bottom) {
            Text(label, style = MaterialTheme.typography.labelLarge, color = p.muted, modifier = Modifier.weight(1f))
            Text(Logic.fmt(grams), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(" g" + (energyShare?.let { " · ${Logic.fmt(it * 100)}% of kcal" } ?: ""), style = MaterialTheme.typography.bodySmall,
                color = p.muted, modifier = Modifier.padding(bottom = 2.dp))
        }
        Spacer(Modifier.height(4.dp))
        if (grams > 0) MealStrip(parts, grams, "g", pick) else Muted("None logged")
    }
}
