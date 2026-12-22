package app.bodycontext

import app.bodycontext.ui.SummaryScreen
import androidx.compose.ui.unit.dp
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.runtime.Composable
import androidx.compose.material3.IconButton
import androidx.compose.material.icons.filled.DonutLarge
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.background
import androidx.activity.compose.BackHandler
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.imePadding
import androidx.activity.viewModels
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Chat
import androidx.compose.material.icons.filled.AccessibilityNew
import androidx.compose.material.icons.filled.Restaurant
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.ShowChart
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import app.bodycontext.ui.BodyContextTheme
import app.bodycontext.ui.BodyScreen
import app.bodycontext.ui.ChatScreen
import app.bodycontext.ui.LogScreen
import app.bodycontext.ui.SettingsScreen
import app.bodycontext.ui.SignInScreen
import app.bodycontext.ui.TrendsScreen

private enum class Tab(val label: String, val icon: ImageVector) {
    Log("Log", Icons.Default.Restaurant), Summary("Summary", Icons.Default.DonutLarge), Trends("Trends", Icons.Default.ShowChart),
    Body("Body", Icons.Default.AccessibilityNew), Chat("Chat", Icons.AutoMirrored.Filled.Chat)
}

/** Slim header: screen title on the left, Settings behind the gear on the right (or a back arrow while in Settings). */
@Composable
private fun Header(title: String, inSettings: Boolean, onSettings: () -> Unit, onBack: () -> Unit) {
    Row(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background).statusBarsPadding().height(52.dp).padding(horizontal = 4.dp),
        verticalAlignment = Alignment.CenterVertically) {
        if (inSettings) IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
        else Spacer(Modifier.width(12.dp))
        Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
        if (!inSettings) IconButton(onClick = onSettings) { Icon(Icons.Default.Settings, "Settings") }
    }
}

class MainActivity : ComponentActivity() {
    private val model: AppModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            BodyContextTheme {
                val signedIn by model.signedIn.collectAsState()
                val notice by model.notice.collectAsState()
                val busy by model.busy.collectAsState()
                val snackbar = remember { SnackbarHostState() }
                var tab by rememberSaveable { mutableStateOf(Tab.Log) }
                var inSettings by rememberSaveable { mutableStateOf(false) }
                BackHandler(enabled = inSettings) { inSettings = false }
                LaunchedEffect(notice) {
                    val n = notice ?: return@LaunchedEffect
                    val result = snackbar.showSnackbar(n.text, n.action, withDismissAction = n.action == null,
                        duration = if (n.action != null) SnackbarDuration.Long else SnackbarDuration.Short)
                    if (result == SnackbarResult.ActionPerformed) n.onAction?.invoke()
                }
                Scaffold(
                    containerColor = MaterialTheme.colorScheme.background,
                    snackbarHost = { SnackbarHost(snackbar) },
                    topBar = {
                        if (signedIn) Header(if (inSettings) "Settings" else tab.label, inSettings,
                            onSettings = { inSettings = true; model.refreshMe() }, onBack = { inSettings = false })
                    },
                    bottomBar = {
                        if (signedIn) NavigationBar {
                            Tab.entries.forEach { t ->
                                NavigationBarItem(selected = !inSettings && tab == t, onClick = { tab = t; inSettings = false },
                                    icon = { Icon(t.icon, null) }, label = { Text(t.label) })
                            }
                        }
                    },
                ) { padding ->
                    // Shrink the screen above the keyboard so a focused text field scrolls into view instead of hiding under it.
                    Box(Modifier.padding(padding).consumeWindowInsets(padding).imePadding()) {
                        if (!signedIn) SignInScreen(model) else if (inSettings) SettingsScreen(model) else when (tab) {
                            Tab.Log -> LogScreen(model)
                            Tab.Summary -> SummaryScreen(model)
                            Tab.Trends -> TrendsScreen(model)
                            Tab.Body -> BodyScreen(model)
                            Tab.Chat -> ChatScreen(model)
                        }
                        if (busy != null && signedIn) LinearProgressIndicator(Modifier.fillMaxWidth().align(Alignment.TopCenter))
                    }
                }
            }
        }
    }
}
