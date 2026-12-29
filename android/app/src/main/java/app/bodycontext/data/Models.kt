package app.bodycontext.data

import kotlinx.serialization.Serializable

// Field names match the API's JSON exactly.

@Serializable
data class Goal(
    val kcal_min: Double? = null, val kcal_max: Double? = null,
    val protein_g_min: Double? = null, val protein_g_per_day: Double? = null,
    val steps_per_day: Double? = null,
)

@Serializable
data class Units(val weight: String = "kg", val waist: String = "cm")

@Serializable
data class Settings(val goal: Goal = Goal(), val units: Units = Units(), val timezone: String = "UTC", val diet: String = "")

@Serializable
data class HealthStatus(
    val connected: Boolean = false, val connected_at: String? = null, val sleep: Boolean = false,
    val body: Boolean = false, val last_sync: String? = null,
)

@Serializable
data class SignInResponse(val token: String, val new_user: Boolean = false, val email: String, val settings: Settings, val health: HealthStatus)

@Serializable
data class Me(val email: String, val today: String, val settings: Settings, val health: HealthStatus, val ai_left: Int, val ai_limit: Int)

@Serializable
data class Ingredient(
    val name: String = "", val amount: String = "", val kcal: Double? = null, val protein_g: Double? = null,
    val carbs_g: Double? = null, val fat_g: Double? = null, val fiber_g: Double? = null,
)

@Serializable
data class Recipe(
    val ingredients: List<Ingredient> = emptyList(), val batch_cooked_g: Double? = null,
    val portion_fraction: Double? = null, val yield_note: String? = null, val batch: Map<String, Double?>? = null,
)

@Serializable
data class FoodItem(
    val id: String? = null, val date: String? = null, val meal: String? = "", val food: String = "",
    val quantity: String? = "", val status: String? = "Consumed", val source: String? = null, val notes: String? = null,
    val kcal: Double? = null, val protein_g: Double? = null, val carbs_g: Double? = null, val fat_g: Double? = null,
    val fiber_g: Double? = null, val sugar_g: Double? = null, val sodium_mg: Double? = null,
    val confidence: String? = null, val recipe: Recipe? = null, val factor: Double? = null,
    /** Web pages the AI took the numbers from. */
    val sources: List<Source>? = null,
    /** Set on drafts the AI just corrected after a follow-up message. */
    val changed: Boolean? = null,
)

@Serializable
data class Source(val title: String = "", val url: String = "")

@Serializable
data class Usual(
    val food: String, val quantity: String = "", val meal: String = "", val group: String = "Other",
    val times: Int = 0, val score: Double = 0.0, val last_date: String = "",
    val kcal: Double? = null, val protein_g: Double? = null, val carbs_g: Double? = null, val fat_g: Double? = null,
    val fiber_g: Double? = null, val sugar_g: Double? = null, val sodium_mg: Double? = null,
)

@Serializable
data class DayView(
    val date: String, val today: String, val entries: List<FoodItem> = emptyList(),
    val totals: Map<String, Double> = emptyMap(), val finished: Boolean = false, val usuals: List<Usual> = emptyList(),
    val meals: List<String> = emptyList(), val goal: Goal = Goal(), val last_food_day: String? = null,
    val steps: Double? = null, val ai_left: Int = 0, val ai_limit: Int = 0,
    val burn: Double? = null, val sleep_hours: Double? = null,
)

@Serializable
data class ParseResponse(val items: List<FoodItem>, val ai_left: Int = 0)

@Serializable
data class SaveResponse(val ids: List<String> = emptyList(), val date: String = "")

@Serializable
data class DailyRow(
    val date: String, val intake_kcal: Double? = null, val protein_g: Double? = null,
    val food_log_complete: Boolean = false, val total_burn_kcal_estimate: Double? = null,
    val steps: Double? = null, val weight_kg: Double? = null, val waist_cm: Double? = null,
    val longest_sleep_hours: Double? = null,
)

@Serializable
data class Summary(
    val mean_intake_kcal_on_complete_days: Double? = null, val mean_protein_g_on_complete_days: Double? = null,
    val mean_total_burn_kcal_on_paired_days: Double? = null, val mean_estimated_balance_kcal_on_paired_days: Double? = null,
    val kcal_target_min: Double? = null, val kcal_target_max: Double? = null, val kcal_target_days_in_range: Int? = null,
    val protein_target_g: Double? = null, val protein_target_min_g: Double? = null, val protein_target_days_met: Int? = null,
    val steps_target: Double? = null, val mean_longest_sleep_hours: Double? = null,
)

@Serializable
data class Coverage(val requested_days: Int = 0, val complete_food_days: Int = 0, val paired_energy_days: Int = 0,
                    val wearable_days: Int = 0, val weight_days: Int = 0)

@Serializable
data class TrendView(val start: String, val end: String, val days: Int, val label: String? = null, val by: String = "day")

@Serializable
data class Dashboard(
    val daily: List<DailyRow> = emptyList(), val summary: Summary = Summary(), val coverage: Coverage = Coverage(),
    val view: TrendView, val warnings: List<String> = emptyList(), val first_day: String? = null,
    val health: HealthStatus = HealthStatus(),
)

@Serializable
data class BodyEntry(
    val date: String, val weight_kg: Double? = null, val waist_cm: Double? = null,
    val body_fat_pct: Double? = null, val source: String = "you",
)

@Serializable
data class Composition(
    val date: String, val weight_kg: Double? = null, val body_fat_pct: Double? = null, val source: String = "you",
    val fat_mass_kg: Double? = null, val lean_mass_kg: Double? = null,
)

@Serializable
data class BodyView(
    val today: String, val entries: List<BodyEntry> = emptyList(), val composition: List<Composition> = emptyList(),
    val fitbit_body_connected: Boolean = false, val warnings: List<String> = emptyList(),
)

@Serializable
data class ChatMessage(val role: String, val content: String)

@Serializable
data class ChatResponse(val answer: String, val ai_left: Int = 0)

@Serializable
data class HealthResponse(val health: HealthStatus, val warnings: List<String> = emptyList())

@Serializable
data class SettingsResponse(val settings: Settings)
