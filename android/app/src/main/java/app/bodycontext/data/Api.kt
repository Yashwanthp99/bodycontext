package app.bodycontext.data

import android.content.Context
import app.bodycontext.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.serializer
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import java.io.IOException
import java.net.URLEncoder
import java.util.TimeZone
import java.util.concurrent.TimeUnit

class ApiException(
    val status: Int, message: String,
    val signIn: Boolean = false, val quota: Boolean = false, val reconnectHealth: Boolean = false,
) : Exception(message)

val JSON = Json { ignoreUnknownKeys = true; explicitNulls = false; encodeDefaults = true }

/** The BodyContext API. Every call is a suspend function that throws [ApiException] with a readable message. */
class Api(context: Context, val session: Session, private val base: String = BuildConfig.API_URL.trimEnd('/')) {
    private val cacheDir = File(context.cacheDir, "api").apply { mkdirs() }
    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS).readTimeout(90, TimeUnit.SECONDS).writeTimeout(60, TimeUnit.SECONDS)
        .build()
    private val jsonType = "application/json".toMediaType()

    suspend fun <T> request(method: String, path: String, body: JsonElement?, ser: KSerializer<T>, cacheKey: String? = null): T =
        withContext(Dispatchers.IO) {
            val builder = Request.Builder().url(base + path)
                .header("Accept", "application/json")
                .method(method, body?.let { JSON.encodeToString(JsonElement.serializer(), it).toRequestBody(jsonType) }
                    ?: if (method == "POST" || method == "PUT") "{}".toRequestBody(jsonType) else null)
            session.token?.let { builder.header("Authorization", "Bearer $it") }
            val text = try {
                http.newCall(builder.build()).execute().use { response ->
                    val raw = response.body?.string().orEmpty()
                    if (!response.isSuccessful) throw toError(response.code, raw)
                    raw
                }
            } catch (e: IOException) {
                // Offline: show the last copy we had, if any, so the screen isn't empty.
                cacheKey?.let { key -> File(cacheDir, key).takeIf { it.exists() }?.readText() }
                    ?.let { return@withContext JSON.decodeFromString(ser, it) }
                throw ApiException(0, "No connection. Check your internet and try again.")
            }
            cacheKey?.let { File(cacheDir, it).writeText(text) }
            JSON.decodeFromString(ser, text)
        }

    private fun toError(code: Int, raw: String): ApiException {
        val obj = runCatching { JSON.parseToJsonElement(raw) as JsonObject }.getOrNull()
        fun flag(name: String) = obj?.get(name)?.jsonPrimitive?.booleanOrNull == true
        val message = obj?.get("error")?.jsonPrimitive?.contentOrNull
            ?: if (code >= 500) "The server had a problem. Try again in a minute." else "Request failed ($code)"
        return ApiException(code, message, signIn = code == 401 || flag("signin"), quota = flag("quota"),
            reconnectHealth = flag("reconnect_health"))
    }

    private suspend inline fun <reified T> get(path: String, cacheKey: String? = null) = request("GET", path, null, serializer<T>(), cacheKey)
    private suspend inline fun <reified T> post(path: String, body: JsonElement) = request("POST", path, body, serializer<T>())
    private fun enc(v: String) = URLEncoder.encode(v, "UTF-8")
    private inline fun <reified T> toJson(value: T) = JSON.encodeToJsonElement(serializer<T>(), value)

    // ---- account
    suspend fun signInGoogle(idToken: String): SignInResponse =
        post("/v1/auth/google", buildJsonObject { put("id_token", idToken); put("timezone", TimeZone.getDefault().id) })

    suspend fun signInDev(email: String): SignInResponse =
        post("/v1/auth/dev", buildJsonObject { put("email", email); put("timezone", TimeZone.getDefault().id); put("seed", true) })

    suspend fun me(): Me = get("/v1/me", "me.json")
    suspend fun saveSettings(changes: JsonObject): Settings = request("PUT", "/v1/settings", changes, serializer<SettingsResponse>()).settings
    suspend fun deleteAccount() { request("DELETE", "/v1/account", null, serializer<JsonObject>()) }
    suspend fun exportCsv(): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/v1/export.csv").header("Authorization", "Bearer ${session.token}").build()
        try {
            http.newCall(req).execute().use { r -> if (!r.isSuccessful) throw toError(r.code, r.body?.string().orEmpty()); r.body!!.string() }
        } catch (e: IOException) { throw ApiException(0, "No connection. Check your internet and try again.") }
    }

    // ---- food log
    suspend fun day(date: String?): DayView = get("/v1/day" + (date?.let { "?day=${enc(it)}" } ?: ""), "day-${date ?: "today"}.json")
    suspend fun parse(text: String, image: String?, meals: List<String>, drafts: List<FoodItem> = emptyList()): ParseResponse =
        post("/v1/log/parse", buildJsonObject {
            put("text", text); image?.let { put("image", it) }
            if (drafts.isNotEmpty()) put("drafts", toJson(drafts))
            put("meals", JSON.encodeToJsonElement(serializer<List<String>>(), meals))
        })
    suspend fun save(date: String, items: List<FoodItem>): SaveResponse =
        post("/v1/log", buildJsonObject { put("date", date); put("items", toJson(items)) })
    suspend fun update(id: String, item: FoodItem, date: String? = null) {
        request("PATCH", "/v1/log/${enc(id)}", buildJsonObject { put("item", toJson(item)); date?.let { put("date", it) } }, serializer<JsonObject>())
    }
    suspend fun delete(id: String) { request("DELETE", "/v1/log/${enc(id)}", null, serializer<JsonObject>()) }
    suspend fun finishDay(date: String, finished: Boolean) {
        post<JsonObject>("/v1/day/finish", buildJsonObject { put("date", date); put("finished", finished) })
    }

    // ---- trends, body, chat
    suspend fun dashboard(range: String, month: String?): Dashboard =
        get("/v1/dashboard?range=${enc(range)}" + (month?.let { "&month=${enc(it)}" } ?: ""), "dash-$range-${month ?: ""}.json")
    suspend fun body(): BodyView = get("/v1/body", "body.json")
    suspend fun saveBody(date: String, weightKg: Double?, waistCm: Double?, fatPct: Double?) {
        post<JsonObject>("/v1/body", buildJsonObject {
            put("date", date); put("weight_kg", weightKg); put("waist_cm", waistCm); put("body_fat_pct", fatPct)
        })
    }
    suspend fun deleteBody(date: String) { request("DELETE", "/v1/body/${enc(date)}", null, serializer<JsonObject>()) }
    suspend fun chat(question: String, days: Int, history: List<ChatMessage>): ChatResponse =
        post("/v1/chat", buildJsonObject {
            put("allow", true); put("question", question); put("days", days); put("history", toJson(history))
        })

    // ---- Google Health
    suspend fun connectHealth(code: String): HealthResponse = post("/v1/health/connect", buildJsonObject { put("server_auth_code", code) })
    suspend fun syncHealth(): HealthResponse = post("/v1/health/sync", buildJsonObject { })
    suspend fun disconnectHealth(): HealthResponse = request("DELETE", "/v1/health", null, serializer<HealthResponse>())

    fun clearCache() { cacheDir.listFiles()?.forEach { it.delete() } }
}
