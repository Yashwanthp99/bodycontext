package app.bodycontext.data

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt

/** Pure helpers shared by the screens (unit-tested in src/test). */
object Logic {
    /** The fixed meals, in day order (the server uses the same list). */
    val MEALS = listOf("Breakfast", "Brunch", "Morning snack", "Lunch", "Evening snack", "Dinner", "Night snack")
    val GROUP_ORDER = MEALS

    /** The meal you're most likely logging right now. Brunch is never guessed; pick it yourself. */
    fun mealNow(time: LocalTime = LocalTime.now()): String {
        val m = time.hour * 60 + time.minute
        return when {
            m < 5 * 60 -> "Night snack"
            m < 10 * 60 + 30 -> "Breakfast"
            m < 12 * 60 -> "Morning snack"
            m < 15 * 60 -> "Lunch"
            m < 18 * 60 -> "Evening snack"
            m < 21 * 60 + 30 -> "Dinner"
            else -> "Night snack"
        }
    }

    /** The meal for "now", taken from the server's list when it has it. */
    fun guessMeal(meals: List<String>, time: LocalTime = LocalTime.now()): String {
        val want = mealNow(time).lowercase()
        return meals.firstOrNull { it.lowercase() == want } ?: meals.firstOrNull { it.lowercase().startsWith(want) } ?: mealNow(time)
    }

    /** 2 favourites from every meal (3 where there's room), current meal first; max 12. */
    fun quickPicks(all: List<Usual>, now: String = mealNow(), max: Int = 12): List<Usual> {
        val names = all.map { it.group }.distinct()
        val known = GROUP_ORDER.filter { it in names }
        val order = known.filter { it == now } + known.filter { it != now }
        val byGroup = order.associateWith { g -> all.filter { it.group == g && it.score >= 0.3 } }
        val picked = order.associateWith { mutableListOf<Usual>() }
        var count = 0
        for (round in 0..2) for (g in order) {
            val u = byGroup.getValue(g).getOrNull(round)
            if (count < max && u != null) { picked.getValue(g).add(u); count++ }
        }
        return order.flatMap { picked.getValue(it) }
    }

    fun scaled(u: Usual, factor: Double, meal: String): FoodItem {
        fun s(v: Double?) = v?.let { (it * factor * 10 + 1e-6).roundToInt() / 10.0 }  // nudge: 49.95 must round up
        val qty = if (factor == 1.0) u.quantity else "${fmt(factor, 2)} × ${u.quantity.ifBlank { "usual portion" }}"
        return FoodItem(meal = meal, food = u.food, quantity = qty, status = "Consumed", source = "usual", confidence = "high",
            notes = "Your usual, as last logged ${shortDate(u.last_date)}", factor = factor,
            kcal = s(u.kcal), protein_g = s(u.protein_g), carbs_g = s(u.carbs_g), fat_g = s(u.fat_g),
            fiber_g = s(u.fiber_g), sugar_g = s(u.sugar_g), sodium_mg = s(u.sodium_mg))
    }

    data class Week(val start: String, val days: Int, val foodDays: Int, val kcal: Double?, val protein: Double?,
                    val burn: Double?, val steps: Double?, val weight: Double?)

    /** Monday–Sunday means. Food averages use only finished days. */
    fun byWeek(daily: List<DailyRow>): List<Week> =
        daily.groupBy { LocalDate.parse(it.date).with(DayOfWeek.MONDAY).toString() }.map { (start, rows) ->
            val food = rows.filter { it.food_log_complete }
            Week(start, rows.size, food.size, mean(food.map { it.intake_kcal }), mean(food.map { it.protein_g }),
                mean(rows.map { it.total_burn_kcal_estimate }), mean(rows.map { it.steps }), mean(rows.map { it.weight_kg }))
        }

    fun mean(values: List<Double?>): Double? = values.filterNotNull().takeIf { it.isNotEmpty() }?.average()

    /** Calendar status: 2 = hit, 1 = hit one of two, 0 = missed, null = no data. */
    fun dayStatus(r: DailyRow, metric: String, goal: Goal, stepsGoal: Double): Int? {
        val food = r.food_log_complete && r.intake_kcal != null
        val pLo = goal.protein_g_min ?: goal.protein_g_per_day
        val p = if (food && pLo != null) (r.protein_g ?: 0.0) >= pLo else null
        val k = if (food && (goal.kcal_min != null || goal.kcal_max != null))
            (goal.kcal_min == null || r.intake_kcal!! >= goal.kcal_min) && (goal.kcal_max == null || r.intake_kcal!! <= goal.kcal_max) else null
        return when (metric) {
            "protein" -> p?.let { if (it) 2 else 0 }
            "kcal" -> k?.let { if (it) 2 else 0 }
            "steps" -> r.steps?.let { if (it >= stepsGoal) 2 else 0 }
            else -> if (p == null && k == null) null else listOf(p, k).count { it == true }.let { hits ->
                if (p == null || k == null) (if (hits > 0) 1 else 0) else hits
            }
        }
    }

    // ---- units & formatting
    const val LB_PER_KG = 2.20462
    const val CM_PER_IN = 2.54
    fun fromKg(kg: Double, unit: String) = if (unit == "lb") kg * LB_PER_KG else kg
    fun toKg(v: Double, unit: String) = if (unit == "lb") v / LB_PER_KG else v
    fun fromCm(cm: Double, unit: String) = if (unit == "in") cm / CM_PER_IN else cm
    fun toCm(v: Double, unit: String) = if (unit == "in") v * CM_PER_IN else v

    /** 1234.0 -> "1,234"; with decimals = 1: 12.25 -> "12.3", 12.0 -> "12". Locale-aware separators. */
    fun fmt(v: Double?, decimals: Int = 0): String {
        if (v == null) return "—"
        val pattern = if (decimals <= 0) "#,##0" else "#,##0." + "#".repeat(decimals)
        return java.text.DecimalFormat(pattern, java.text.DecimalFormatSymbols.getInstance(Locale.getDefault())).format(v)
    }

    fun fmt1(v: Double?) = fmt(v, 1)

    fun signed(v: Double, decimals: Int = 1): String =
        (if (v > 0.0) "+" else if (v < 0.0) "−" else "±") + String.format(Locale.getDefault(), "%.${decimals}f", abs(v))

    fun shortDate(iso: String?): String {
        if (iso.isNullOrBlank()) return ""
        val d = runCatching { LocalDate.parse(iso) }.getOrNull() ?: return iso
        val today = LocalDate.now()
        return when (d) {
            today -> "today"
            today.minusDays(1) -> "yesterday"
            else -> d.format(DateTimeFormatter.ofPattern(if (d.year == today.year) "EEE, MMM d" else "MMM d, yyyy", Locale.getDefault()))
        }
    }

    fun monthDay(iso: String): String = LocalDate.parse(iso).format(DateTimeFormatter.ofPattern("MMM d", Locale.getDefault()))
}
