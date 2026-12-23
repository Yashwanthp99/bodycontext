package app.bodycontext.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import app.bodycontext.AppModel
import app.bodycontext.BuildConfig
import app.bodycontext.data.GoogleAuth

@Composable
fun SignInScreen(model: AppModel) {
    val activity = LocalContext.current as android.app.Activity
    val busy by model.busy.collectAsState()
    var devEmail by remember { mutableStateOf("tester@example.com") }
    Column(Modifier.fillMaxSize().padding(28.dp), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
        Text("BodyContext", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(10.dp))
        Text("Log food by typing, talking or photographing the label, and see it next to your Fitbit activity and body measurements.",
            textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyLarge)
        Spacer(Modifier.height(28.dp))
        Button(onClick = {
            model.signInWith {
                GoogleAuth.signIn(activity)?.let { model.api.signInGoogle(it) }
                    ?: null.also { model.say("Sign-in didn't finish. Try again, and if it keeps happening, email bodycontext.support@gmail.com.") }
            }
        }, enabled = busy == null, modifier = Modifier.fillMaxWidth()) { Text(if (busy != null) busy!! else "Continue with Google") }
        Spacer(Modifier.height(10.dp))
        Muted("You can connect Fitbit / Google Health after signing in.")
        if (BuildConfig.DEV_LOGIN) {
            Spacer(Modifier.height(36.dp))
            Muted("Debug build: sign in to the local dev server (sample data)")
            OutlinedTextField(devEmail, { devEmail = it }, singleLine = true, modifier = Modifier.fillMaxWidth().padding(top = 6.dp))
            OutlinedButton(onClick = { model.signInWith { model.api.signInDev(devEmail) } }, enabled = busy == null,
                modifier = Modifier.fillMaxWidth().padding(top = 6.dp)) { Text("Dev sign-in") }
        }
    }
}
