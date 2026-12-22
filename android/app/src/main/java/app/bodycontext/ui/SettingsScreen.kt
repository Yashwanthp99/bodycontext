package app.bodycontext.ui

import android.content.Intent
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import app.bodycontext.AppModel
import app.bodycontext.BuildConfig
import app.bodycontext.data.ApiException
import app.bodycontext.data.GoogleAuth
import app.bodycontext.data.Logic
import kotlinx.coroutines.launch
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject
import java.io.File

@Composable
fun SettingsScreen(model: AppModel) {
    val me by model.me.collectAsState()
    val context = LocalContext.current
    val activity = context as android.app.Activity
    val scope = rememberCoroutineScope()
    var confirmDelete by remember { mutableStateOf(false) }
    val goal = me?.settings?.goal
    val consent = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { r ->
        GoogleAuth.codeFromConsent(activity, r.data)?.let { model.connectHealth(it) } ?: model.say("Fitbit / Google Health wasn't connected")
    }
    fun connect() = scope.launch {
        try {
            when (val a = GoogleAuth.authorizeHealth(activity)) {
                is GoogleAuth.HealthAuth.Code -> model.connectHealth(a.code)
                is GoogleAuth.HealthAuth.NeedsConsent -> consent.launch(IntentSenderRequest.Builder(a.intent.intentSender).build())
            }
        } catch (e: ApiException) { model.say(e.message ?: "Couldn't connect") }
    }

    LazyColumn(contentPadding = androidx.compose.foundation.layout.PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            SectionCard(title = "Account") {
                Text(me?.email ?: model.session.email.orEmpty())
                Muted(me?.let { if (it.ai_left < 0) "Unlimited AI uses" else "${it.ai_left} of ${it.ai_limit} AI uses left today" } ?: "")
                TextButton(onClick = { model.signOut() }) { Text("Sign out") }
            }
        }
        item {
            SectionCard(title = "Fitbit / Google Health") {
                val h = me?.health
                if (h?.connected == true) {
                    Text("Connected", fontWeight = FontWeight.SemiBold, color = LocalPalette.current.good)
                    Muted(listOfNotNull("Steps & calories", "sleep".takeIf { h.sleep }, "scale weight & body fat".takeIf { h.body }).joinToString(" · ") +
                        (h.last_sync?.let { "\nLast synced ${it.take(16).replace('T', ' ')} UTC" } ?: ""))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                        FilledTonalButton(onClick = { model.syncHealth() }) { Text("Sync now") }
                        OutlinedButton(onClick = { model.disconnectHealth() }) { Text("Disconnect") }
                    }
                } else {
                    Muted("Read-only access to steps, calories burned, sleep and smart-scale readings, shown next to your food log.")
                    Button(onClick = { connect() }, modifier = Modifier.padding(top = 8.dp)) { Text("Connect Fitbit / Google Health") }
                }
            }
        }
        if (goal != null) item {
            var kMin by remember(goal) { mutableStateOf(Logic.fmt(goal.kcal_min).replace(",", "")) }
            var kMax by remember(goal) { mutableStateOf(Logic.fmt(goal.kcal_max).replace(",", "")) }
            var pMin by remember(goal) { mutableStateOf(Logic.fmt(goal.protein_g_min).replace(",", "")) }
            var pGoal by remember(goal) { mutableStateOf(Logic.fmt(goal.protein_g_per_day).replace(",", "")) }
            var steps by remember(goal) { mutableStateOf(Logic.fmt(goal.steps_per_day).replace(",", "")) }
            var diet by remember(me) { mutableStateOf(me?.settings?.diet.orEmpty()) }
            SectionCard(title = "Goals") {
                @Composable
                fun num(label: String, v: String, set: (String) -> Unit, m: Modifier) = OutlinedTextField(v, { set(it.filter(Char::isDigit)) }, m,
                    label = { Text(label) }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    num("Calories from", kMin, { kMin = it }, Modifier.weight(1f)); num("to", kMax, { kMax = it }, Modifier.weight(1f))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                    num("Protein at least (g)", pMin, { pMin = it }, Modifier.weight(1f)); num("Protein goal (g)", pGoal, { pGoal = it }, Modifier.weight(1f))
                }
                num("Steps per day", steps, { steps = it }, Modifier.fillMaxWidth().padding(top = 8.dp))
                OutlinedTextField(diet, { diet = it.take(120) }, Modifier.fillMaxWidth().padding(top = 8.dp), singleLine = true,
                    label = { Text("Diet note for AI estimates (optional)") }, placeholder = { Text("e.g. vegetarian, no added sugar") })
                Button(onClick = {
                    model.saveSettings(buildJsonObject {
                        putJsonObject("goal") {
                            kMin.toIntOrNull()?.let { put("kcal_min", it) }; kMax.toIntOrNull()?.let { put("kcal_max", it) }
                            pMin.toIntOrNull()?.let { put("protein_g_min", it) }; pGoal.toIntOrNull()?.let { put("protein_g_per_day", it) }
                            steps.toIntOrNull()?.let { put("steps_per_day", it) }
                        }
                        put("diet", diet)
                    }, done = "Goals saved")
                }, modifier = Modifier.fillMaxWidth().padding(top = 10.dp)) { Text("Save goals") }
            }
        }
        item {
            SectionCard(title = "Your data") {
                OutlinedButton(onClick = {
                    scope.launch {
                        try {
                            val csv = model.exportCsv()
                            val dir = File(context.cacheDir, "exports").apply { mkdirs() }
                            val file = File(dir, "bodycontext-export.csv").apply { writeText(csv) }
                            val uri = FileProvider.getUriForFile(context, "${BuildConfig.APPLICATION_ID}.files", file)
                            context.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/csv")
                                .putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), "Export your log"))
                        } catch (e: ApiException) { model.say(e.message ?: "Export failed") }
                    }
                }, modifier = Modifier.fillMaxWidth()) { Text("Export as CSV") }
                OutlinedButton(onClick = {
                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(BuildConfig.API_URL.trimEnd('/') + "/privacy")))
                }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) { Text("Privacy policy") }
                TextButton(onClick = { confirmDelete = true }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
                    Text("Delete account", color = LocalPalette.current.over)
                }
            }
        }
        item { Column { Muted("BodyContext ${BuildConfig.VERSION_NAME}. Calorie, burn and body-composition numbers are estimates, not medical advice.") } }
    }
    if (confirmDelete) AlertDialog(onDismissRequest = { confirmDelete = false },
        title = { Text("Delete your account?") },
        text = { Text("This permanently deletes your food log, measurements, Fitbit data, goals and settings, and disconnects Google Health. It can't be undone. Export first if you want a copy.") },
        confirmButton = { TextButton(onClick = { confirmDelete = false; model.deleteAccount() }) { Text("Delete everything", color = LocalPalette.current.over) } },
        dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Cancel") } })
}
