package app.bodycontext.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import app.bodycontext.AppModel
import app.bodycontext.data.Dashboard
import app.bodycontext.data.Logic
import java.time.LocalDate
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.util.Locale

private class TrendSeries(d: Dashboard, wu: String) {
    val weekly = d.view.by == "week"
    val labels: List<String>
    val intake: List<Double?>; val burn: List<Double?>; val protein: List<Double?>; val steps: List<Double?>; val weight: List<Double?>
    val dates: List<String>
    init {
        if (weekly) {
            val w = Logic.byWeek(d.daily)
            dates = w.map { it.start }; labels = w.map { Logic.monthDay(it.start) }
            intake = w.map { it.kcal }; burn = w.map { it.burn }; protein = w.map { it.protein }; steps = w.map { it.steps }
            weight = w.map { it.weight?.let { kg -> Logic.fromKg(kg, wu) } }
        } else {
            val rows = d.daily
            dates = rows.map { it.date }; labels = rows.map { it.date.substring(5).replace('-', '/') }
            intake = rows.map { if (it.food_log_complete) it.intake_kcal else null }; burn = rows.map { it.total_burn_kcal_estimate }
            protein = rows.map { if (it.food_log_complete) it.protein_g else null }; steps = rows.map { it.steps }
            weight = rows.map { it.weight_kg?.let { kg -> Logic.fromKg(kg, wu) } }
        }
    }
    fun when_(i: Int) = if (weekly) "Week of ${Logic.monthDay(dates[i])}" else Logic.shortDate(dates[i]).replaceFirstChar { it.uppercase() }
    val hasSteps get() = steps.any { it != null }
    val hasWeight get() = weight.count { it != null } >= 2
}

private fun notesFor(d: Dashboard) = d.warnings.filter { it.startsWith("Fitbit") || it.startsWith("Older") || it.contains("Fewer than 7") }

private val RANGES = listOf("7" to "7 days", "14" to "14 days", "28" to "28 days", "3m" to "3M", "6m" to "6M", "9m" to "9M", "max" to "Max")

@Composable
fun TrendsScreen(model: AppModel) {
    val dash by model.dashboard.collectAsState()
    val range by model.range.collectAsState()
    val month by model.month.collectAsState()
    val loading by model.loading.collectAsState()
    val me by model.me.collectAsState()
    val p = LocalPalette.current
    val goal = me?.settings?.goal ?: model.settings.goal
    val wu = me?.settings?.units?.weight ?: "kg"
    var calMetric by remember { mutableStateOf("both") }

    val series = remember(dash, wu) { dash?.let { TrendSeries(it, wu) } }
    val sections = dash?.let { d ->
        listOf(null, null, "Summary", "Calories", "Protein", "Steps".takeIf { series!!.hasSteps }, "Weight".takeIf { series!!.hasWeight },
            "Consistency", "Notes".takeIf { notesFor(d).isNotEmpty() || !d.health.connected })
            .filterIndexed { i, label -> i < 2 || label != null }
    } ?: listOf(null)
    val listState = rememberLazyListState()

    Box(Modifier.fillMaxSize()) {
    LazyColumn(state = listState, contentPadding = ScreenPadding, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                RANGES.forEach { (key, label) ->
                    FilterChip(selected = month == null && range == key, onClick = { model.pickRange(key) }, label = { Text(label) })
                }
                MonthChip(dash?.first_day, month) { model.pickRange(range, it) }
            }
            if ("dash" in loading) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 4.dp))
        }
        val d = dash ?: return@LazyColumn
        val t = series ?: return@LazyColumn
        val weekly = t.weekly
        val labels = t.labels; val intake = t.intake; val burn = t.burn; val protein = t.protein; val steps = t.steps; val weight = t.weight
        fun when_(i: Int) = t.when_(i)
        item {
            Muted(buildString {
                append(d.view.label ?: "${Logic.monthDay(d.view.start)} – ${Logic.monthDay(LocalDate.parse(d.view.end).minusDays(1).toString())}")
                append(" · ends yesterday, since today's log isn't finished")
                if (weekly) append(". Each bar is a weekly average (Mon–Sun); food averages use finished days only.")
            })
        }
        item {
            val s = d.summary
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatTile("Avg calories", Logic.fmt(s.mean_intake_kcal_on_complete_days), "kcal",
                    s.kcal_target_days_in_range?.let { "$it of ${d.coverage.complete_food_days} days in range" }, modifier = Modifier.weight(1f))
                StatTile("Avg protein", Logic.fmt(s.mean_protein_g_on_complete_days), "g",
                    s.protein_target_days_met?.let { "$it of ${d.coverage.complete_food_days} days ≥ ${Logic.fmt(s.protein_target_min_g)} g" },
                    modifier = Modifier.weight(1f))
                StatTile("Avg balance", s.mean_estimated_balance_kcal_on_paired_days?.let { Logic.signed(it, 0) } ?: "—", "kcal",
                    "${d.coverage.paired_energy_days} days with burn", modifier = Modifier.weight(1f))
            }
        }
        item {
            SectionCard(title = "Calories in vs. burned") {
                TrendChart(labels, listOf(
                    Series("Eaten", intake, p.accent, colors = intake.mapIndexed { i, v -> if (v != null && burn[i] != null && v > burn[i]!!) p.over else p.accent }),
                    Series("Fitbit burn", burn, p.ink, line = true),
                ), goal.kcal_min, goal.kcal_max, "kcal", detail = { i ->
                    "${when_(i)}: ${Logic.fmt(intake[i])} eaten · ${Logic.fmt(burn[i])} burned"
                })
                Muted("Red bars: ate more than Fitbit says you burned. Burn is an estimate and already includes exercise.", Modifier.padding(top = 6.dp))
            }
        }
        item {
            val pLo = goal.protein_g_min ?: goal.protein_g_per_day
            SectionCard(title = "Protein per day") {
                TrendChart(labels, listOf(Series("Protein (g)", protein, p.accent,
                    colors = protein.map { if (it != null && pLo != null && it >= pLo) p.good else p.accent })),
                    pLo, goal.protein_g_per_day, "g", detail = { i -> "${when_(i)}: ${Logic.fmt(protein[i])} g protein" })
                Muted("Green: reached at least ${Logic.fmt(pLo)} g.", Modifier.padding(top = 6.dp))
            }
        }
        if (t.hasSteps) item {
            val target = d.summary.steps_target ?: goal.steps_per_day ?: 10000.0
            SectionCard(title = "Daily steps") {
                TrendChart(labels, listOf(Series("Steps", steps, p.accent, colors = steps.map { if (it != null && it >= target) p.good else p.accent })),
                    target, target, detail = { i -> "${when_(i)}: ${Logic.fmt(steps[i])} steps" })
                Muted("Green: hit ${Logic.fmt(target)} steps.", Modifier.padding(top = 6.dp))
            }
        }
        if (t.hasWeight) item {
            SectionCard(title = "Weight") {
                TrendChart(labels, listOf(Series("Weight ($wu)", weight, p.accent, line = true)), fromZero = false,
                    detail = { i -> "${when_(i)}: ${Logic.fmt1(weight[i])} $wu" })
            }
        }
        item {
            SectionCard(title = "Consistency") {
                Segments(listOf("both" to "Both", "protein" to "Protein", "kcal" to "Calories", "steps" to "Steps"), calMetric,
                    { calMetric = it }, Modifier.fillMaxWidth().padding(bottom = 10.dp))
                ConsistencyCalendar(d.daily, calMetric, goal, d.summary.steps_target ?: 10000.0, wu)
            }
        }
        val notes = notesFor(d)
        if (notes.isNotEmpty() || !d.health.connected) item {
            SectionCard {
                if (!d.health.connected) Muted("Connect Fitbit / Google Health in Settings to see steps and calories burned.")
                notes.forEach { Muted(it) }
            }
        }
    }
    SectionDots(listState, sections)
    }
}

@Composable
private fun MonthChip(firstDay: String?, selected: String?, onPick: (String?) -> Unit) {
    var open by remember { mutableStateOf(false) }
    val months = remember(firstDay) {
        val start = firstDay?.let { YearMonth.from(LocalDate.parse(it)) } ?: YearMonth.now()
        generateSequence(YearMonth.now()) { it.minusMonths(1) }.takeWhile { it >= start }.take(36).toList()
    }
    val fmt = DateTimeFormatter.ofPattern("MMMM yyyy", Locale.getDefault())
    Box {
        FilterChip(selected = selected != null, onClick = { open = true },
            label = { Text(selected?.let { YearMonth.parse(it).format(fmt) } ?: "Month ▾") })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            if (selected != null) DropdownMenuItem(text = { Text("Back to ranges") }, onClick = { onPick(null); open = false })
            months.forEach { m -> DropdownMenuItem(text = { Text(m.format(fmt)) }, onClick = { onPick(m.toString()); open = false }) }
        }
    }
}
