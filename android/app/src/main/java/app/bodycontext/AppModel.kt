package app.bodycontext

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import app.bodycontext.data.Api
import app.bodycontext.data.ApiException
import app.bodycontext.data.BodyView
import app.bodycontext.data.ChatMessage
import app.bodycontext.data.Dashboard
import app.bodycontext.data.DayView
import app.bodycontext.data.FoodItem
import app.bodycontext.data.Logic
import app.bodycontext.data.Me
import app.bodycontext.data.Session
import app.bodycontext.data.Settings
import app.bodycontext.data.SignInResponse
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import java.time.LocalDate

/** All app state. Screens read the StateFlows and call these methods; nothing else talks to the API. */
class AppModel(app: Application) : AndroidViewModel(app) {
    val session = Session(app)
    val api = Api(app, session)

    data class Notice(val text: String, val action: String? = null, val onAction: (() -> Unit)? = null, val id: Long = System.nanoTime())

    val signedIn = MutableStateFlow(session.token != null)
    val me = MutableStateFlow<Me?>(null)
    val notice = MutableStateFlow<Notice?>(null)
    val busy = MutableStateFlow<String?>(null)   // label of the action in progress

    // Log tab
    val selectedDate = MutableStateFlow<String?>(null) // null = today
    val day = MutableStateFlow<DayView?>(null)
    val drafts = MutableStateFlow<List<FoodItem>>(emptyList())
    val aiLeft = MutableStateFlow<Int?>(null)

    // Trends / Body / Chat
    val range = MutableStateFlow("14")
    val month = MutableStateFlow<String?>(null)
    val dashboard = MutableStateFlow<Dashboard?>(null)
    val body = MutableStateFlow<BodyView?>(null)
    val chat = MutableStateFlow<List<ChatMessage>>(emptyList())
    val chatAllowed = MutableStateFlow(false)
    val loading = MutableStateFlow(setOf<String>())

    val settings: Settings get() = me.value?.settings ?: Settings()

    init { if (signedIn.value) refreshAll() }

    fun say(text: String, action: String? = null, onAction: (() -> Unit)? = null) { notice.value = Notice(text, action, onAction) }

    /** Runs an API call with consistent error handling. */
    private fun run(label: String? = null, key: String? = null, block: suspend () -> Unit): Job = viewModelScope.launch {
        if (label != null) busy.value = label
        if (key != null) loading.update { it + key }
        try {
            block()
        } catch (e: ApiException) {
            if (e.signIn) signOutLocal("Please sign in again.") else say(e.message ?: "Something went wrong")
        } catch (e: Exception) {
            say("Something went wrong: ${e.message}")
        } finally {
            if (label != null) busy.value = null
            if (key != null) loading.update { it - key }
        }
    }

    // ---------- account
    fun completeSignIn(response: SignInResponse) {
        session.token = response.token
        session.email = response.email
        signedIn.value = true
        refreshAll()
    }

    fun signInWith(block: suspend () -> SignInResponse?) = run("Signing in…") { block()?.let { completeSignIn(it) } }

    private fun signOutLocal(message: String? = null) {
        session.clear(); api.clearCache()
        me.value = null; day.value = null; dashboard.value = null; body.value = null; chat.value = emptyList(); drafts.value = emptyList()
        signedIn.value = false
        message?.let { say(it) }
    }

    fun signOut() = signOutLocal()

    fun deleteAccount() = run("Deleting your account…") {
        api.deleteAccount()
        signOutLocal("Your account and all your data were deleted.")
    }

    fun refreshAll() {
        refreshMe(); loadDay(); loadDashboard(); loadBody()
    }

    fun refreshMe() = run(key = "me") { me.value = api.me().also { aiLeft.value = it.ai_left } }

    fun saveSettings(changes: JsonObject, done: String = "Saved") = run("Saving…") {
        val s = api.saveSettings(changes)
        me.update { it?.copy(settings = s) }
        say(done)
        loadDay(); loadDashboard()
    }

    // ---------- food log
    val todayIso get() = day.value?.today ?: me.value?.today ?: LocalDate.now().toString()
    val activeDate get() = selectedDate.value ?: todayIso

    fun loadDay() = run(key = "day") {
        day.value = api.day(selectedDate.value).also { aiLeft.value = it.ai_left }
    }

    fun shiftDay(by: Long) {
        val next = LocalDate.parse(activeDate).plusDays(by)
        if (next > LocalDate.parse(todayIso)) return
        selectedDate.value = if (next.toString() == todayIso) null else next.toString()
        loadDay()
    }

    /** With drafts waiting, the message can also correct them ("it was 2 packets"): the AI returns the whole new list. */
    fun estimate(text: String, image: String?, onDone: () -> Unit) = run("Estimating…") {
        val before = drafts.value
        val r = api.parse(text, image, day.value?.meals.orEmpty(), before)
        aiLeft.value = r.ai_left
        val meal = Logic.guessMeal(day.value?.meals.orEmpty())
        val items = r.items.map { item -> item.copy(meal = item.meal?.takeIf { m -> m.isNotBlank() } ?: meal) }
        drafts.value = items
        onDone()
        if (before.isNotEmpty()) {
            // Untouched drafts come back exactly as sent, so they match one of `before`.
            val changed = items.count { it.changed == true }
            val kept = items.count { it.changed != true && before.any { b -> b.food == it.food && b.kcal == it.kcal } }
            val added = items.size - changed - kept
            val removed = (before.size - changed - kept).coerceAtLeast(0)
            val parts = listOfNotNull("updated $changed".takeIf { changed > 0 }, "added $added".takeIf { added > 0 },
                "removed $removed".takeIf { removed > 0 })
            say(if (parts.isEmpty()) "No changes to your drafts" else parts.joinToString(", ").replaceFirstChar { it.uppercase() } + " — check before saving")
        }
    }

    fun addDraft(item: FoodItem) = drafts.update { it + item }
    fun updateDraft(index: Int, item: FoodItem) = drafts.update { list -> list.mapIndexed { i, d -> if (i == index) item else d } }
    fun removeDraft(index: Int) = drafts.update { list -> list.filterIndexed { i, _ -> i != index } }

    fun saveDrafts() = run("Saving…") {
        val items = drafts.value
        if (items.isEmpty()) return@run
        val date = activeDate
        val r = api.save(date, items)
        drafts.value = emptyList()
        loadDay(); invalidateTrends()
        say("Saved ${items.size} item${if (items.size == 1) "" else "s"} for ${Logic.shortDate(date)}", "Undo") {
            run("Undoing…") { r.ids.forEach { api.delete(it) }; loadDay(); invalidateTrends() }
        }
    }

    fun logAgain(item: FoodItem) = run("Saving…") {
        api.save(activeDate, listOf(item.copy(id = null, date = null)))
        loadDay(); invalidateTrends()
        say("Logged ${item.food} again")
    }

    fun updateEntry(item: FoodItem, newDate: String?) = run("Saving…") {
        api.update(item.id!!, item, newDate)
        loadDay(); invalidateTrends()
        say(if (newDate != null && newDate != activeDate) "Moved to ${Logic.shortDate(newDate)}" else "Updated")
    }

    fun deleteEntry(item: FoodItem) = run("Deleting…") {
        api.delete(item.id!!)
        loadDay(); invalidateTrends()
        say("Deleted ${item.food}", "Undo") {
            run("Restoring…") { api.save(item.date ?: activeDate, listOf(item.copy(id = null, date = null))); loadDay(); invalidateTrends() }
        }
    }

    fun finishDay(finished: Boolean) = run("Saving…") {
        api.finishDay(activeDate, finished)
        loadDay(); invalidateTrends()
        say(if (finished) "Day marked finished — it now counts in Trends" else "Day reopened")
    }

    // ---------- trends
    private fun invalidateTrends() { loadDashboard(); }

    fun pickRange(r: String, m: String? = null) {
        range.value = r; month.value = m
        loadDashboard()
    }

    fun loadDashboard() = run(key = "dash") { dashboard.value = api.dashboard(range.value, month.value) }

    // ---------- body
    fun loadBody() = run(key = "body") { body.value = api.body() }

    fun saveBody(date: String, weightKg: Double?, waistCm: Double?, fatPct: Double?, onDone: () -> Unit) = run("Saving…") {
        api.saveBody(date, weightKg, waistCm, fatPct)
        onDone()
        loadBody(); loadDashboard()
        say("Saved for ${Logic.shortDate(date)}")
    }

    fun deleteBody(date: String) = run("Deleting…") {
        api.deleteBody(date); loadBody(); loadDashboard(); say("Deleted ${Logic.shortDate(date)}")
    }

    // ---------- chat
    fun ask(question: String, days: Int) = run("Thinking…") {
        val history = chat.value
        chat.value = history + ChatMessage("user", question)
        try {
            val r = api.chat(question, days, history)
            aiLeft.value = r.ai_left
            chat.update { it + ChatMessage("assistant", r.answer) }
        } catch (e: ApiException) {
            chat.value = history  // let them retry the same question
            throw e
        }
    }

    // ---------- Google Health
    fun connectHealth(code: String) = run("Connecting Fitbit…") {
        val r = api.connectHealth(code)
        me.update { it?.copy(health = r.health) }
        say(r.warnings.firstOrNull() ?: "Fitbit / Google Health connected")
        loadDay(); loadDashboard(); loadBody()
    }

    fun syncHealth() = run("Syncing…") {
        val r = api.syncHealth()
        me.update { it?.copy(health = r.health) }
        say(r.warnings.firstOrNull() ?: "Synced")
        loadDay(); loadDashboard(); loadBody()
    }

    fun disconnectHealth() = run("Disconnecting…") {
        val r = api.disconnectHealth()
        me.update { it?.copy(health = r.health) }
        say("Fitbit / Google Health disconnected")
    }

    suspend fun exportCsv(): String = api.exportCsv()
}
