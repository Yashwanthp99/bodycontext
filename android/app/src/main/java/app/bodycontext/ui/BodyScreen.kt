package app.bodycontext.ui

import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import app.bodycontext.AppModel
import app.bodycontext.data.Composition
import app.bodycontext.data.Logic
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset

private val UNIT_SLOT = 112.dp  // same width for kg|lb, cm|in and % so all three inputs line up

@Composable
fun BodyScreen(model: AppModel) {
    val body by model.body.collectAsState()
    val me by model.me.collectAsState()
    val units = me?.settings?.units
    val wu = units?.weight ?: "kg"
    val cu = units?.waist ?: "cm"
    var compDays by remember { mutableStateOf(91) }
    var deleting by remember { mutableStateOf<String?>(null) }

    fun setUnits(w: String = wu, c: String = cu) = model.saveSettings(buildJsonObject {
        putJsonObject("units") { put("weight", w); put("waist", c) }
    }, done = "Units updated")

    val listState = rememberLazyListState()
    Box(Modifier.fillMaxSize()) {
    LazyColumn(state = listState, contentPadding = ScreenPadding, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { MeasureCard(model, wu, cu, onWeightUnit = { setUnits(w = it) }, onWaistUnit = { setUnits(c = it) }) }
        item {
            SectionCard(title = "Body composition", trailing = {
                Segments(listOf("30" to "1M", "91" to "3M", "182" to "6M"), compDays.toString(), { compDays = it.toInt() })
            }) { CompositionContent(body?.composition.orEmpty(), body?.fitbit_body_connected == true, compDays, wu) }
        }
        item {
            SectionCard(title = "Recent entries") {
                val entries = body?.entries.orEmpty()
                if (entries.isEmpty()) Muted("No entries yet.")
                entries.forEachIndexed { i, e ->
                    val prev = entries.drop(i + 1).firstOrNull { it.weight_kg != null }
                    Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(Logic.shortDate(e.date).replaceFirstChar { it.uppercase() }, fontWeight = FontWeight.Medium)
                                if (e.source == "fitbit") { Box(Modifier.width(6.dp)); Pill("Fitbit") }
                            }
                            if (e.weight_kg != null && prev?.weight_kg != null)
                                Muted("${Logic.signed(Logic.fromKg(e.weight_kg, wu) - Logic.fromKg(prev.weight_kg, wu))} $wu vs. previous")
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(e.weight_kg?.let { "${Logic.fmt1(Logic.fromKg(it, wu))} $wu" } ?: "—")
                            Muted(listOfNotNull(e.waist_cm?.let { "${Logic.fmt1(Logic.fromCm(it, cu))} $cu waist" },
                                e.body_fat_pct?.let { "${Logic.fmt1(it)}% fat" }).joinToString(" · "))
                        }
                        if (e.source == "you") IconButton(onClick = { deleting = e.date }) { Icon(Icons.Default.Delete, "Delete ${e.date}") }
                        else Box(Modifier.width(48.dp))
                    }
                    if (i < entries.lastIndex) HorizontalDivider()
                }
            }
        }
    }
    SectionDots(listState, listOf("Log measurements", "Body composition", "Recent entries"))
    }
    deleting?.let { d ->
        AlertDialog(onDismissRequest = { deleting = null }, title = { Text("Delete ${Logic.shortDate(d)}?") },
            text = { Text("Removes the weight, waist and body fat you entered for that day.") },
            confirmButton = { TextButton(onClick = { model.deleteBody(d); deleting = null }) { Text("Delete") } },
            dismissButton = { TextButton(onClick = { deleting = null }) { Text("Cancel") } })
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MeasureCard(model: AppModel, wu: String, cu: String, onWeightUnit: (String) -> Unit, onWaistUnit: (String) -> Unit) {
    val today = model.todayIso
    var date by remember(today) { mutableStateOf(today) }
    var weight by remember { mutableStateOf("") }
    var waist by remember { mutableStateOf("") }
    var fat by remember { mutableStateOf("") }
    var picking by remember { mutableStateOf(false) }
    val busy by model.busy.collectAsState()
    SectionCard(title = "Log measurements", trailing = {
        OutlinedButton(onClick = { picking = true }) { Text(Logic.shortDate(date).replaceFirstChar { it.uppercase() }) }
    }) {
        @Composable
        fun field(label: String, hint: String?, value: String, onChange: (String) -> Unit, slot: @Composable () -> Unit) {
            Column(Modifier.padding(vertical = 4.dp)) {
                Row(verticalAlignment = Alignment.Bottom) {
                    Text(label, style = MaterialTheme.typography.labelLarge)
                    hint?.let { Muted("  $it") }
                }
                Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value, { v -> onChange(v.filter { it.isDigit() || it == '.' }) }, Modifier.weight(1f),
                        singleLine = true, placeholder = { Text("optional") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
                    Box(Modifier.width(UNIT_SLOT), contentAlignment = Alignment.Center) { slot() }
                }
            }
        }
        field("Weight", null, weight, { weight = it }) { Segments(listOf("kg" to "kg", "lb" to "lb"), wu, onWeightUnit, Modifier.fillMaxWidth()) }
        field("Waist", "at the navel", waist, { waist = it }) { Segments(listOf("cm" to "cm", "in" to "in"), cu, onWaistUnit, Modifier.fillMaxWidth()) }
        field("Body fat", "smart scale or gym scan", fat, { fat = it }) {
            // Same footprint as the kg|lb and cm|in toggles, but plainly a label, not a control.
            Box(Modifier.fillMaxWidth().height(40.dp).border(1.dp, MaterialTheme.colorScheme.outline, RoundedCornerShape(50)),
                contentAlignment = Alignment.Center) { Text("%", style = MaterialTheme.typography.labelLarge) }
        }
        Button(onClick = {
            val w = weight.toDoubleOrNull(); val c = waist.toDoubleOrNull(); val f = fat.toDoubleOrNull()
            if (w == null && c == null && f == null) { model.say("Enter a weight, waist or body fat value"); return@Button }
            model.saveBody(date, w?.let { Logic.toKg(it, wu) }, c?.let { Logic.toCm(it, cu) }, f) { weight = ""; waist = ""; fat = "" }
        }, enabled = busy == null, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) { Text("Save") }
        Muted("Weigh in the morning after the bathroom, before eating, a few times a week. Waist once a week. Saving the same date again updates it.",
            Modifier.padding(top = 6.dp))
    }
    if (picking) {
        val zoneMillis = { iso: String -> LocalDate.parse(iso).atStartOfDay().toInstant(ZoneOffset.UTC).toEpochMilli() }
        val state = rememberDatePickerState(initialSelectedDateMillis = zoneMillis(date), selectableDates = object : SelectableDates {
            override fun isSelectableDate(utcTimeMillis: Long) = utcTimeMillis <= zoneMillis(today)
        })
        DatePickerDialog(onDismissRequest = { picking = false }, confirmButton = {
            TextButton(onClick = {
                state.selectedDateMillis?.let { date = Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate().toString() }
                picking = false
            }) { Text("OK") }
        }, dismissButton = { TextButton(onClick = { picking = false }) { Text("Cancel") } }) { DatePicker(state) }
    }
}

@Composable
private fun CompositionContent(all: List<Composition>, fitbitConnected: Boolean, days: Int, wu: String) {
    val p = LocalPalette.current
    val since = LocalDate.now().minusDays(days.toLong()).toString()
    val rows = all.filter { it.date >= since }
    val weights = rows.filter { it.weight_kg != null }
    val fats = rows.filter { it.body_fat_pct != null }
    val comp = rows.filter { it.lean_mass_kg != null }

    fun change(list: List<Composition>, value: (Composition) -> Double, unit: String, goodWhenUp: Boolean?): Pair<String, Boolean> {
        if (list.size < 2) return (if (list.isEmpty()) "no data yet" else "on ${Logic.monthDay(list.last().date)}") to false
        val d = value(list.last()) - value(list.first())
        val good = goodWhenUp != null && kotlin.math.abs(d) >= 0.05 && (if (goodWhenUp) d > 0 else d < 0)
        return "${Logic.signed(d)}$unit since ${Logic.monthDay(list.first().date)}" to good
    }
    val (wNote, _) = change(weights, { Logic.fromKg(it.weight_kg!!, wu) }, " $wu", null)
    val (fNote, fGood) = change(fats, { it.body_fat_pct!! }, " pts", false)
    val (lNote, lGood) = change(comp, { Logic.fromKg(it.lean_mass_kg!!, wu) }, " $wu", true)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        StatTile("Weight", weights.lastOrNull()?.let { Logic.fmt1(Logic.fromKg(it.weight_kg!!, wu)) } ?: "—", wu, wNote, modifier = Modifier.weight(1f))
        StatTile("Body fat", fats.lastOrNull()?.let { Logic.fmt1(it.body_fat_pct) } ?: "—", "%", fNote, fGood, Modifier.weight(1f))
        StatTile("Lean mass", comp.lastOrNull()?.let { Logic.fmt1(Logic.fromKg(it.lean_mass_kg!!, wu)) } ?: "—", wu, lNote, lGood, Modifier.weight(1f))
    }
    if (comp.size < 2) {
        Column(Modifier.padding(top = 12.dp)) {
            Text(if (comp.size == 1) "One reading so far" else "Track fat vs. muscle", fontWeight = FontWeight.SemiBold)
            Text(if (comp.size == 1) "Add body fat again in 2–4 weeks (same scale, same time of day) to see whether you're losing fat and keeping or gaining muscle."
                 else "Add your body fat % when you log weight, from a gym scan (InBody, DEXA) or a smart scale. Lean mass and fat mass are worked out for you.",
                style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 4.dp))
            Muted(if (fitbitConnected) "A Fitbit Aria scale (or body fat logged in the Fitbit app) appears here automatically."
                  else "Have a Fitbit scale? Connect Fitbit / Google Health in Settings and its readings appear here.", Modifier.padding(top = 6.dp))
        }
        return
    }
    val base = comp.first()
    val lean = comp.map { Logic.fromKg(it.lean_mass_kg!!, wu) - Logic.fromKg(base.lean_mass_kg!!, wu) }
    val fatM = comp.map { Logic.fromKg(it.fat_mass_kg!!, wu) - Logic.fromKg(base.fat_mass_kg!!, wu) }
    Muted("CHANGE SINCE ${Logic.monthDay(base.date).uppercase()}", Modifier.padding(top = 14.dp, bottom = 4.dp))
    TrendChart(comp.map { Logic.monthDay(it.date) }, listOf(
        Series("Lean mass ($wu)", lean, p.accent, line = true),
        Series("Fat mass ($wu)", fatM, p.over, line = true),
    ), zero = true, height = 180, detail = { i -> "${Logic.monthDay(comp[i].date)}: lean ${Logic.signed(lean[i])}, fat ${Logic.signed(fatM[i])} $wu" })
    val dl = lean.last(); val df = fatM.last()
    val verdict = when {
        dl >= 0 && df < 0 -> "recomposition is working."
        dl < 0 && df < 0 -> "losing both — check protein and training."
        dl > 0 && df > 0 -> "gaining both — a slow bulk."
        else -> "keep logging to see a clearer trend."
    }
    Text("Lean ${Logic.signed(dl)} $wu, fat ${Logic.signed(df)} $wu since ${Logic.monthDay(base.date)}: $verdict",
        style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 8.dp))
}
