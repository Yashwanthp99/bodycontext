package app.bodycontext.ui

import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import app.bodycontext.AppModel

private val STARTERS = listOf("How was my protein this week?", "Am I eating in a deficit?", "What should I change to lose waist fat?")

@Composable
fun ChatScreen(model: AppModel) {
    val messages by model.chat.collectAsState()
    val allowed by model.chatAllowed.collectAsState()
    val busy by model.busy.collectAsState()
    val aiLeft by model.aiLeft.collectAsState()
    var question by rememberSaveable { mutableStateOf("") }
    var days by rememberSaveable { mutableStateOf("14") }
    val list = rememberLazyListState()
    val p = LocalPalette.current
    LaunchedEffect(messages.size) { if (messages.isNotEmpty()) list.animateScrollToItem(messages.lastIndex) }

    Column(Modifier.fillMaxSize()) {
        LazyColumn(Modifier.weight(1f), state = list, contentPadding = androidx.compose.foundation.layout.PaddingValues(12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item {
                SectionCard(title = "Ask about your data") {
                    Muted("Answers use your daily totals, Fitbit days and measurements for the period you pick. Each question uses one AI estimate.")
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp)) {
                        Checkbox(allowed, { model.chatAllowed.value = it })
                        Text("Send my daily summaries to OpenAI to answer (not stored, not used for training)")
                    }
                    Segments(listOf("7" to "7 days", "14" to "14 days", "28" to "28 days"), days, { days = it }, Modifier.fillMaxWidth())
                }
            }
            if (messages.isEmpty()) item {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    STARTERS.forEach { s -> AssistChip(onClick = { question = s }, label = { Text(s) }) }
                }
            }
            items(messages) { m ->
                val mine = m.role == "user"
                Box(Modifier.fillMaxWidth(), contentAlignment = if (mine) Alignment.CenterEnd else Alignment.CenterStart) {
                    val bubble = Modifier.widthIn(max = 320.dp).clip(RoundedCornerShape(16.dp))
                        .background(if (mine) p.accent else p.surface2).padding(12.dp)
                    if (mine) Text(m.content, bubble, color = Color.White) else ChatAnswer(m.content, bubble)
                }
            }
            if (busy == "Thinking…") item { Muted("Thinking…") }
        }
        Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(question, { question = it }, Modifier.weight(1f), placeholder = { Text("Ask a question") }, maxLines = 4,
                supportingText = { aiLeft?.let { Text(if (it < 0) "Unlimited AI uses" else "$it AI uses left today") } })
            IconButton(onClick = {
                if (!allowed) model.say("Tick the box to allow sending your summaries first")
                else if (question.isNotBlank()) { model.ask(question.trim(), days.toInt()); question = "" }
            }, enabled = busy == null && question.isNotBlank()) { Icon(Icons.AutoMirrored.Filled.Send, "Send") }
        }
    }
}

/** Shows an answer with the little formatting the assistant uses: **bold**, "- " bullets and paragraphs. */
@Composable
private fun ChatAnswer(text: String, modifier: Modifier) {
    val p = LocalPalette.current
    Column(modifier, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        text.trim().lines().map { it.trimEnd() }.filter { it.isNotBlank() }.forEach { raw ->
            val line = raw.trimStart().removePrefix("#").removePrefix("#").removePrefix("#").trimStart()
            val bullet = Regex("^([-*•]|\\d+[.)])\\s+").find(line)
            if (bullet != null) Row {
                Text(if (bullet.value.first().isDigit()) bullet.value.trim() + " " else "•  ", color = p.muted)
                Text(boldSpans(line.substring(bullet.value.length)), color = p.ink)
            } else Text(boldSpans(line), color = p.ink)
        }
    }
}

private fun boldSpans(line: String) = buildAnnotatedString {
    var rest = line
    while (true) {
        val start = rest.indexOf("**")
        val end = if (start >= 0) rest.indexOf("**", start + 2) else -1
        if (start < 0 || end < 0) { append(rest.replace("**", "")); break }
        append(rest.substring(0, start))
        withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(rest.substring(start + 2, end)) }
        rest = rest.substring(end + 2)
    }
}
