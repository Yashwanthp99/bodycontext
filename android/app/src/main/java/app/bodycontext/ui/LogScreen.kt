package app.bodycontext.ui

import kotlinx.coroutines.launch
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.foundation.border
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.Animatable
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.speech.RecognizerIntent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CameraAlt
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material.icons.filled.Replay
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import app.bodycontext.AppModel
import app.bodycontext.data.FoodItem
import app.bodycontext.data.Logic
import app.bodycontext.data.Usual
import java.time.LocalDate

@Composable
fun LogScreen(model: AppModel) {
    val day by model.day.collectAsState()
    val drafts by model.drafts.collectAsState()
    val aiLeft by model.aiLeft.collectAsState()
    val busy by model.busy.collectAsState()
    val context = LocalContext.current
    var text by rememberSaveable { mutableStateOf("") }
    var photo by remember { mutableStateOf<Bitmap?>(null) }
    var camera by remember { mutableStateOf(false) }
    var editing by remember { mutableStateOf<FoodItem?>(null) }
    var deleting by remember { mutableStateOf<FoodItem?>(null) }
    var showAll by remember { mutableStateOf(false) }
    var draftEditing by remember { mutableStateOf<Int?>(null) }

    val cameraPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) camera = true else model.say("Allow camera access to photograph labels (or pick a photo from the gallery)")
    }
    val gallery = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) runCatching { photo = Images.fromUri(context, uri) }.onFailure { model.say("Couldn't open that photo") }
    }
    val speech = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        r.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()?.let { spoken ->
            text = listOf(text.trim(), spoken).filter { it.isNotEmpty() }.joinToString(" ")
        }
    }
    if (camera) CameraCapture(onPhoto = { photo = it; camera = false }, onClose = { camera = false })

    val meals = day?.meals.orEmpty()
    val usuals = day?.usuals.orEmpty()
    // One entry per list item below: the date bar has no dot of its own.
    val sections = listOf(null, "Today", "Add food") + listOfNotNull("Check before saving".takeIf { drafts.isNotEmpty() },
        "Quick Add".takeIf { usuals.isNotEmpty() }, "Logged")
    val listState = rememberLazyListState()
    val scope = rememberCoroutineScope()
    // Quick Add puts the food in "Check before saving" (above), which may be off screen: confirm it and offer a jump there.
    fun addUsual(u: Usual, factor: Double, announce: Boolean = true) {
        val item = Logic.scaled(u, factor, Logic.guessMeal(meals))
        model.addDraft(item)
        if (announce) model.say("Added ${item.food} — review and save it above", "Review") {
            scope.launch { listState.animateScrollToItem(3) }
        }
    }
    Box(Modifier.fillMaxSize()) {
    LazyColumn(state = listState, contentPadding = ScreenPadding, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { DateBar(model) }
        item {
            SectionCard {
                val t = day?.totals.orEmpty()
                val g = day?.goal ?: model.settings.goal
                val kcal = t["kcal"] ?: 0.0
                val protein = t["protein_g"] ?: 0.0
                Meter("Calories", kcal, g.kcal_min, g.kcal_max, maxOf((g.kcal_max ?: 2500.0) * 1.25, kcal * 1.05), "kcal", overIsBad = true)
                Meter("Protein", protein, g.protein_g_min, g.protein_g_per_day, maxOf(200.0, protein * 1.05), "g", overIsBad = false)
                val c = t["carbs_g"]; val f = t["fat_g"]
                Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                    Muted("Carbs ${Logic.fmt(c)} g · Fat ${Logic.fmt(f)} g" + (t["fiber_g"]?.takeIf { it > 0 }?.let { " · Fiber ${Logic.fmt(it)} g" } ?: ""))
                    day?.steps?.let { Muted("${Logic.fmt(it)} steps") }
                }
            }
        }
        item {
            SectionCard(title = "Add food") {
                OutlinedTextField(value = text, onValueChange = { text = it }, modifier = Modifier.fillMaxWidth().heightIn(min = 96.dp),
                    placeholder = { Text(if (drafts.isNotEmpty()) "Add more food, or correct the items below: “it was 2 packets”, “make the rice 150 g”, “remove the coke”…"
                        else "e.g. 2 eggs and toast. Or a recipe: ate 200 g paneer masala; batch had 400 g paneer, 2 tbsp oil…") },
                    minLines = 3)
                photo?.let { bmp ->
                    Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Image(bmp.asImageBitmap(), "Selected photo", Modifier.size(72.dp).clip(RoundedCornerShape(10.dp)), contentScale = ContentScale.Crop)
                        TextButton(onClick = { photo = null }) { Text("Remove photo") }
                    }
                }
                Row(Modifier.fillMaxWidth().padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = {
                        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                            .putExtra(RecognizerIntent.EXTRA_PROMPT, "Say what you ate")
                        runCatching { speech.launch(intent) }.onFailure { model.say("Voice input isn't available on this phone") }
                    }, Modifier.weight(1f), contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 10.dp)) {
                        Icon(Icons.Default.Mic, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Speak", maxLines = 1, softWrap = false)
                    }
                    OutlinedButton(onClick = {
                        if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) camera = true
                        else cameraPermission.launch(Manifest.permission.CAMERA)
                    }, Modifier.weight(1f), contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 10.dp)) {
                        Icon(Icons.Default.CameraAlt, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Camera", maxLines = 1, softWrap = false)
                    }
                    OutlinedButton(onClick = { gallery.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                        contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 14.dp)) {
                        Icon(Icons.Default.PhotoLibrary, "Choose photo from gallery", Modifier.size(18.dp))
                    }
                }
                Button(onClick = {
                    model.estimate(text, photo?.let { Images.toDataUrl(it) }) { text = ""; photo = null }
                }, enabled = busy == null && (text.isNotBlank() || photo != null), modifier = Modifier.fillMaxWidth().padding(top = 10.dp)) {
                    Text(when { busy == "Estimating…" -> "Estimating…"; drafts.isNotEmpty() -> "Add or update drafts"; else -> "Estimate nutrition" })
                }
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Muted(aiLeft?.let { if (it < 0) "Unlimited AI estimates" else "$it of ${day?.ai_limit ?: it} AI estimates left today" } ?: "", Modifier.weight(1f))
                    TextButton(onClick = { model.addDraft(FoodItem(meal = Logic.guessMeal(meals), source = "manual")); draftEditing = drafts.size }) {
                        Text("Enter manually")
                    }
                }
            }
        }
        if (drafts.isNotEmpty()) item {
            SectionCard(title = "Check before saving") {
                drafts.forEachIndexed { i, d ->
                    DraftRow(d, onEdit = { draftEditing = i }, onRemove = { model.removeDraft(i) })
                    if (i < drafts.lastIndex) HorizontalDivider(Modifier.padding(vertical = 6.dp))
                }
                DraftTotal(drafts, dayKcal = day?.totals?.get("kcal") ?: 0.0, date = Logic.shortDate(model.activeDate))
                Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { model.drafts.value = emptyList() }, Modifier.weight(1f)) { Text("Discard") }
                    Button(onClick = { model.saveDrafts() }, enabled = busy == null && drafts.all { it.food.isNotBlank() }, modifier = Modifier.weight(2f)) {
                        Text("Save ${drafts.size} item${if (drafts.size == 1) "" else "s"}")
                    }
                }
            }
        }
        if (usuals.isNotEmpty()) item {
            SectionCard(title = "Quick Add", trailing = { Muted("learned from your log") }) {
                val picks = Logic.quickPicks(usuals)
                picks.chunked(2).forEach { pair ->
                    Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        pair.forEach { u ->
                            UsualCard(u, drafts.count { it.source == "usual" && it.food == u.food }, Modifier.weight(1f)) { addUsual(u, 1.0) }
                        }
                        if (pair.size == 1) Spacer(Modifier.weight(1f))
                    }
                }
                if (usuals.size > picks.size) TextButton(onClick = { showAll = true }, modifier = Modifier.fillMaxWidth()) {
                    Text("More (${usuals.size})")
                }
            }
        }
        item { LoggedList(model, onEdit = { editing = it }, onDelete = { deleting = it }) }
    }
    SectionDots(listState, sections)
    }

    draftEditing?.let { i ->
        drafts.getOrNull(i)?.let { d ->
            ItemSheet(title = if (d.food.isBlank()) "Add food" else "Edit before saving", item = d, meals = meals, date = null,
                onDismiss = { if (d.food.isBlank()) model.removeDraft(i); draftEditing = null },
                onSave = { item, _ -> model.updateDraft(i, item); draftEditing = null })
        } ?: run { draftEditing = null }
    }
    editing?.let { e ->
        ItemSheet(title = "Edit item", item = e, meals = meals, date = e.date ?: model.activeDate, maxDate = model.todayIso,
            onDismiss = { editing = null }, onSave = { item, newDate -> model.updateEntry(item, newDate); editing = null })
    }
    deleting?.let { e ->
        AlertDialog(onDismissRequest = { deleting = null }, title = { Text("Delete ${e.food}?") },
            text = { Text("${Logic.fmt(e.kcal)} kcal · ${Logic.fmt(e.protein_g)} g protein. You can undo right after.") },
            confirmButton = { TextButton(onClick = { model.deleteEntry(e); deleting = null }) { Text("Delete") } },
            dismissButton = { TextButton(onClick = { deleting = null }) { Text("Cancel") } })
    }
    if (showAll) AllUsualsSheet(day?.usuals.orEmpty(), drafts, onAdd = { u, f -> addUsual(u, f, announce = false) },
        onDone = { showAll = false })
}

@Composable
internal fun DateBar(model: AppModel) {
    val day by model.day.collectAsState()
    val date = model.activeDate
    val isToday = date == model.todayIso
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = { model.shiftDay(-1) }) { Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, "Previous day") }
        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(Logic.shortDate(date).replaceFirstChar { it.uppercase() }, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            if (day?.finished == true) Pill("Finished", LocalPalette.current.good)
        }
        IconButton(onClick = { model.shiftDay(1) }, enabled = !isToday) { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, "Next day") }
    }
}

@Composable
private fun UsualCard(u: Usual, added: Int, modifier: Modifier, onAdd: () -> Unit) {
    val p = LocalPalette.current
    // A quick "pop" each time it's added, and a green outline + check while it's waiting in the drafts.
    val pop = remember { Animatable(1f) }
    LaunchedEffect(added) {
        if (added > 0) { pop.snapTo(0.94f); pop.animateTo(1f, spring(dampingRatio = 0.45f, stiffness = 500f)) }
    }
    val border by animateColorAsState(if (added > 0) p.good else Color.Transparent, label = "added")
    Box(modifier.graphicsLayer { scaleX = pop.value; scaleY = pop.value }
        .clip(RoundedCornerShape(14.dp)).background(p.surface2).border(2.dp, border, RoundedCornerShape(14.dp))
        .clickable(onClickLabel = "Add to drafts", onClick = onAdd)
        .semantics(mergeDescendants = true) {
            contentDescription = "Add ${u.food}, ${Logic.fmt(u.kcal)} kcal, ${Logic.fmt(u.protein_g)} g protein" +
                (if (added > 0) ". Added $added" else "")
        }
        .padding(10.dp)) {
        Column(Modifier.padding(end = 22.dp)) {
            Text(u.group, fontSize = 10.sp, color = p.muted, fontWeight = FontWeight.SemiBold, maxLines = 1)
            Text(u.food, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis, lineHeight = 17.sp)
            Text(u.quantity.ifBlank { "usual portion" }, fontSize = 11.sp, color = p.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text("${Logic.fmt(u.kcal)} kcal · ${Logic.fmt(u.protein_g)} g P", fontSize = 11.sp, maxLines = 1)
        }
        if (added > 0) Row(Modifier.align(Alignment.BottomEnd), verticalAlignment = Alignment.CenterVertically) {
            if (added > 1) Text("×$added", fontSize = 11.sp, color = p.good, fontWeight = FontWeight.Bold)
            Icon(Icons.Default.CheckCircle, null, Modifier.size(20.dp), tint = p.good)
        } else Icon(Icons.Default.Add, null, Modifier.align(Alignment.BottomEnd).size(20.dp), tint = p.accent)
    }
}

@Composable
private fun DraftRow(d: FoodItem, onEdit: () -> Unit, onRemove: () -> Unit) {
    val p = LocalPalette.current
    var showRecipe by remember { mutableStateOf(false) }
    Column {
        Row(verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f).clickable(onClick = onEdit)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(d.food.ifBlank { "(no name)" }, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f, fill = false))
                    Spacer(Modifier.width(6.dp))
                    when {
                        d.source != "usual" && !d.sources.isNullOrEmpty() -> Pill("web")
                        d.source == "label" -> Pill("label")
                        d.source == "usual" -> Pill("usual", p.good)
                        d.source == "estimate" -> Pill(if (d.confidence == "low") "rough estimate" else "estimate", p.muted)
                    }
                    if (d.changed == true) { Spacer(Modifier.width(4.dp)); Pill("updated", p.accent) }
                }
                Muted("${d.meal.orEmpty().ifBlank { "No meal" }} · ${d.quantity.orEmpty().ifBlank { "—" }}")
                Text("${Logic.fmt(d.kcal)} kcal · ${Logic.fmt1(d.protein_g)} g P · ${Logic.fmt1(d.carbs_g)} g C · ${Logic.fmt1(d.fat_g)} g F", fontSize = 13.sp)
                d.notes?.takeIf { it.isNotBlank() && d.recipe == null }?.let { Muted(it, maxLines = 3) }
                SourceLinks(d.sources)
            }
            IconButton(onClick = onEdit) { Icon(Icons.Default.Edit, "Edit ${d.food}") }
            IconButton(onClick = onRemove) { Icon(Icons.Default.Close, "Remove ${d.food}") }
        }
        d.recipe?.takeIf { it.ingredients.isNotEmpty() }?.let { r ->
            TextButton(onClick = { showRecipe = !showRecipe }, contentPadding = androidx.compose.foundation.layout.PaddingValues(0.dp)) {
                Text(if (showRecipe) "Hide recipe math" else "Recipe: ${r.ingredients.size} ingredients · ate ${Logic.fmt((r.portion_fraction ?: 0.0) * 100)}% of batch")
            }
            if (showRecipe) Column(Modifier.clip(RoundedCornerShape(10.dp)).background(p.surface2).padding(10.dp).fillMaxWidth()) {
                r.ingredients.forEach { ing ->
                    Row { Text("${ing.name} ${ing.amount}", fontSize = 12.sp, modifier = Modifier.weight(1f)); Text("${Logic.fmt(ing.kcal)} kcal", fontSize = 12.sp) }
                }
                HorizontalDivider(Modifier.padding(vertical = 4.dp))
                Text("Whole batch ≈ ${Logic.fmt(r.batch?.get("kcal"))} kcal / ${Logic.fmt1(r.batch?.get("protein_g"))} g protein" +
                    (r.batch_cooked_g?.let { ", ~${Logic.fmt(it)} g cooked" } ?: ""), fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                r.yield_note?.takeIf { it.isNotBlank() }?.let { Muted(it) }
            }
        }
    }
}

@Composable
private fun LoggedList(model: AppModel, onEdit: (FoodItem) -> Unit, onDelete: (FoodItem) -> Unit) {
    val day by model.day.collectAsState()
    val entries = day?.entries.orEmpty()
    val p = LocalPalette.current
    SectionCard(title = "Logged", trailing = { if (entries.isNotEmpty()) Muted("${entries.size} item${if (entries.size == 1) "" else "s"}") }) {
        if (entries.isEmpty()) { Muted("Nothing logged for ${Logic.shortDate(model.activeDate)} yet."); return@SectionCard }
        val groups = entries.groupBy { it.meal.orEmpty().ifBlank { "Other" } }
        groups.entries.forEachIndexed { gi, (meal, items) ->
            Row(Modifier.fillMaxWidth().padding(top = if (gi == 0) 0.dp else 10.dp, bottom = 2.dp)) {
                Text(meal, fontSize = 12.sp, fontWeight = FontWeight.Bold, color = p.muted, modifier = Modifier.weight(1f))
                Text("${Logic.fmt(items.filter { it.status == "Consumed" }.sumOf { it.kcal ?: 0.0 })} kcal", fontSize = 12.sp, color = p.muted)
            }
            items.forEach { e -> EntryRow(e, onEdit = { onEdit(e) }, onAgain = { model.logAgain(e) }, onDelete = { onDelete(e) }) }
        }
        val finished = day?.finished == true
        val canFinish = !finished && model.activeDate <= model.todayIso
        Spacer(Modifier.height(8.dp))
        if (canFinish) FilledTonalButton(onClick = { model.finishDay(true) }, modifier = Modifier.fillMaxWidth()) { Text("Finish this day") }
        else if (finished) TextButton(onClick = { model.finishDay(false) }, modifier = Modifier.fillMaxWidth()) { Text("Reopen this day") }
        Muted(if (finished) "This day counts in Trends." else "Finish the day when everything's logged so it counts in Trends. Logging a later day also finishes it.")
    }
}

@Composable
private fun EntryRow(e: FoodItem, onEdit: () -> Unit, onAgain: () -> Unit, onDelete: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().clickable(onClick = onEdit).padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(e.food, maxLines = 1, overflow = TextOverflow.Ellipsis, fontWeight = FontWeight.Medium)
            Muted(listOfNotNull(e.quantity?.takeIf { it.isNotBlank() }, e.status?.takeIf { it != "Consumed" }).joinToString(" · ").ifBlank { " " }, maxLines = 1)
        }
        Column(horizontalAlignment = Alignment.End) {
            Text("${Logic.fmt(e.kcal)} kcal", fontSize = 14.sp)
            Muted("${Logic.fmt1(e.protein_g)} g P")
        }
        Box {
            IconButton(onClick = { menu = true }) { Icon(Icons.Default.MoreVert, "Options for ${e.food}") }
            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                DropdownMenuItem(text = { Text("Edit") }, leadingIcon = { Icon(Icons.Default.Edit, null) }, onClick = { menu = false; onEdit() })
                DropdownMenuItem(text = { Text("Log again") }, leadingIcon = { Icon(Icons.Default.Replay, null) }, onClick = { menu = false; onAgain() })
                DropdownMenuItem(text = { Text("Delete") }, leadingIcon = { Icon(Icons.Default.Delete, null) }, onClick = { menu = false; onDelete() })
            }
        }
    }
}

/** Edit any item: name, portion, meal, numbers, and (for saved items) the date. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ItemSheet(title: String, item: FoodItem, meals: List<String>, date: String?, maxDate: String? = null,
              onDismiss: () -> Unit, onSave: (FoodItem, String?) -> Unit) {
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    var food by remember { mutableStateOf(item.food) }
    var qty by remember { mutableStateOf(item.quantity.orEmpty()) }
    var meal by remember { mutableStateOf(item.meal.orEmpty()) }
    var day by remember { mutableStateOf(date.orEmpty()) }
    val nums = remember {
        mutableStateOf(mapOf("kcal" to item.kcal, "protein_g" to item.protein_g, "carbs_g" to item.carbs_g, "fat_g" to item.fat_g,
            "fiber_g" to item.fiber_g, "sugar_g" to item.sugar_g, "sodium_mg" to item.sodium_mg).mapValues { (_, v) -> v?.let { Logic.fmt1(it).replace(",", "") } ?: "" })
    }
    var error by remember { mutableStateOf<String?>(null) }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = sheet) {
        LazyColumn(Modifier.padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(10.dp),
            contentPadding = androidx.compose.foundation.layout.PaddingValues(bottom = 32.dp)) {
            item { Text(title, style = MaterialTheme.typography.titleLarge) }
            if (!item.notes.isNullOrBlank() || !item.sources.isNullOrEmpty()) item {
                Column {
                    item.notes?.takeIf { it.isNotBlank() }?.let { Muted(it) }
                    SourceLinks(item.sources)
                }
            }
            item { OutlinedTextField(food, { food = it }, label = { Text("Food") }, singleLine = true, modifier = Modifier.fillMaxWidth()) }
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(qty, { qty = it }, label = { Text("Portion") }, singleLine = true, modifier = Modifier.weight(1f))
                    MealPicker(meal, meals, Modifier.weight(1f)) { meal = it }
                }
            }
            item {
                val labels = listOf("kcal" to "Calories", "protein_g" to "Protein g", "carbs_g" to "Carbs g", "fat_g" to "Fat g",
                    "fiber_g" to "Fiber g", "sugar_g" to "Sugar g", "sodium_mg" to "Sodium mg")
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    labels.chunked(2).forEach { row ->
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            row.forEach { (key, label) ->
                                OutlinedTextField(nums.value[key].orEmpty(), { v -> nums.value = nums.value + (key to v.filter { it.isDigit() || it == '.' }) },
                                    label = { Text(label) }, singleLine = true, modifier = Modifier.weight(1f),
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
                            }
                            if (row.size == 1) Spacer(Modifier.weight(1f))
                        }
                    }
                }
            }
            if (date != null) item {
                OutlinedTextField(day, { day = it }, label = { Text("Date (YYYY-MM-DD)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            }
            error?.let { item { Text(it, color = MaterialTheme.colorScheme.error) } }
            item {
                Button(onClick = {
                    val n = nums.value.mapValues { (_, v) -> v.toDoubleOrNull() }
                    val newDate = if (date != null) runCatching { LocalDate.parse(day.trim()).toString() }.getOrNull() else null
                    error = when {
                        food.isBlank() -> "Enter a food name"
                        n["kcal"] == null || n["protein_g"] == null -> "Calories and protein are needed"
                        date != null && newDate == null -> "Use a date like 2026-12-21"
                        date != null && maxDate != null && newDate!! > maxDate -> "That date is in the future"
                        else -> null
                    }
                    if (error == null) onSave(item.copy(food = food.trim(), quantity = qty.trim(), meal = meal.trim(),
                        kcal = n["kcal"], protein_g = n["protein_g"], carbs_g = n["carbs_g"], fat_g = n["fat_g"],
                        fiber_g = n["fiber_g"], sugar_g = n["sugar_g"], sodium_mg = n["sodium_mg"],
                        source = item.source ?: "manual"), newDate)
                }, modifier = Modifier.fillMaxWidth()) { Text("Done") }
            }
        }
    }
}

@Composable
fun MealPicker(value: String, meals: List<String>, modifier: Modifier = Modifier, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        OutlinedButton(onClick = { open = true }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp).height(48.dp)) {
            Text(value.ifBlank { "Meal" }, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            meals.forEach { m -> DropdownMenuItem(text = { Text(m) }, onClick = { onPick(m); open = false }) }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AllUsualsSheet(usuals: List<Usual>, drafts: List<FoodItem>, onAdd: (Usual, Double) -> Unit, onDone: () -> Unit) {
    var query by remember { mutableStateOf("") }
    var added by remember { mutableStateOf(0) }
    val p = LocalPalette.current
    ModalBottomSheet(onDismissRequest = onDone, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(horizontal = 20.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Your usual foods", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                TextButton(onClick = onDone) { Text(if (added > 0) "Done ($added)" else "Done") }
            }
            OutlinedTextField(query, { query = it }, placeholder = { Text("Search") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Muted(if (added > 0) "$added added — tap Done, then Save in “Check before saving”." else "Tap a portion to add it to your drafts.",
                Modifier.padding(vertical = 6.dp))
        }
        val shown = usuals.filter { query.isBlank() || it.food.contains(query.trim(), ignoreCase = true) }
        LazyColumn(Modifier.padding(horizontal = 20.dp), contentPadding = androidx.compose.foundation.layout.PaddingValues(bottom = 32.dp)) {
            items(shown, key = { it.food }) { u ->
                Column(Modifier.padding(vertical = 8.dp)) {
                    val inDrafts = drafts.count { it.source == "usual" && it.food == u.food }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(u.food, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f, fill = false))
                        if (inDrafts > 0) {
                            Spacer(Modifier.width(6.dp))
                            Icon(Icons.Default.CheckCircle, null, Modifier.size(16.dp), tint = p.good)
                            Text(" Added" + if (inDrafts > 1) " ×$inDrafts" else "", fontSize = 12.sp, color = p.good, fontWeight = FontWeight.SemiBold)
                        }
                    }
                    Muted("${u.group} · ${u.quantity.ifBlank { "usual portion" }} · ${Logic.fmt(u.kcal)} kcal · ${Logic.fmt(u.protein_g)} g P · ${u.times}×")
                    Row(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf(0.5 to "½", 1.0 to "1×", 1.5 to "1½", 2.0 to "2×").forEach { (f, label) ->
                            Box(Modifier.clip(RoundedCornerShape(50)).background(if (f == 1.0) p.accent.copy(alpha = 0.15f) else p.surface2)
                                .clickable { onAdd(u, f); added++ }.padding(horizontal = 14.dp, vertical = 6.dp)) {
                                Text(label, fontSize = 13.sp, color = if (f == 1.0) p.accent else p.ink, fontWeight = FontWeight.SemiBold)
                            }
                        }
                    }
                }
                HorizontalDivider()
            }
        }
    }
}


/** The total of all drafts, set apart from the item rows so it never reads as the last item's calories. */
@Composable
private fun DraftTotal(drafts: List<FoodItem>, dayKcal: Double, date: String) {
    val kcal = drafts.sumOf { it.kcal ?: 0.0 }
    fun g(sel: (FoodItem) -> Double?) = Logic.fmt(drafts.sumOf { sel(it) ?: 0.0 })
    val shape = RoundedCornerShape(12.dp)
    Column(Modifier.fillMaxWidth().padding(top = 12.dp)
        .background(MaterialTheme.colorScheme.primaryContainer, shape).padding(horizontal = 14.dp, vertical = 10.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("TOTAL · ${drafts.size} item${if (drafts.size == 1) "" else "s"}", fontSize = 11.sp, fontWeight = FontWeight.Bold,
                    letterSpacing = 0.8.sp, color = MaterialTheme.colorScheme.onPrimaryContainer)
                Text("${g { it.protein_g }} g protein · ${g { it.carbs_g }} g carbs · ${g { it.fat_g }} g fat", fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.8f))
            }
            Text("${Logic.fmt(kcal)} kcal", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onPrimaryContainer)
        }
        if (dayKcal > 0) Text("${date.replaceFirstChar { it.uppercase() }} will be ${Logic.fmt(dayKcal + kcal)} kcal after saving", fontSize = 12.sp,
            color = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.8f), modifier = Modifier.padding(top = 4.dp))
        else Text("Adds to $date", fontSize = 12.sp, color = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.8f),
            modifier = Modifier.padding(top = 4.dp))
    }
}

/** "Source: haldiram.com · coca-cola.com" — each site opens the page the AI read the numbers from. */
@Composable
fun SourceLinks(sources: List<app.bodycontext.data.Source>?) {
    if (sources.isNullOrEmpty()) return
    val open = androidx.compose.ui.platform.LocalUriHandler.current
    val p = LocalPalette.current
    Row(Modifier.padding(top = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Muted(if (sources.size == 1) "Source: " else "Sources: ")
        sources.forEachIndexed { i, s ->
            val site = runCatching { java.net.URI(s.url).host.removePrefix("www.") }.getOrNull() ?: s.title
            Text(site + if (i < sources.lastIndex) " · " else "", fontSize = 12.sp, color = p.accent, maxLines = 1,
                overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false)
                    .semantics { contentDescription = "Open source: ${s.title.ifBlank { site }}" }
                    .clickable { runCatching { open.openUri(s.url) } })
        }
    }
}
