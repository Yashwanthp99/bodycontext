package app.bodycontext

import app.bodycontext.data.DailyRow
import app.bodycontext.data.Goal
import app.bodycontext.data.Logic
import app.bodycontext.data.Usual
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.LocalTime

class LogicTest {
    private fun u(food: String, group: String, score: Double = 1.0) = Usual(food = food, group = group, score = score, kcal = 100.0, protein_g = 10.0)

    @Test fun quickPicksTakeTwoPerMealCurrentMealFirst() {
        val all = listOf(u("Oats", "Breakfast"), u("Eggs", "Breakfast"), u("Toast", "Breakfast"),
            u("Rice", "Lunch"), u("Dal", "Lunch"), u("Shake", "Evening snack"), u("Old", "Dinner", score = 0.1))
        val picks = Logic.quickPicks(all, now = "Lunch").map { it.food }
        assertEquals(listOf("Rice", "Dal", "Oats", "Eggs", "Toast", "Shake"), picks)
        assertEquals(4, Logic.quickPicks(all, now = "Lunch", max = 4).size)
    }

    @Test fun guessMealUsesUsersOwnNames() {
        assertEquals("Breakfast", Logic.guessMeal(Logic.MEALS, LocalTime.of(8, 0)))
        assertEquals("Morning snack", Logic.guessMeal(Logic.MEALS, LocalTime.of(11, 0)))
        assertEquals("Evening snack", Logic.guessMeal(Logic.MEALS, LocalTime.of(16, 30)))
        assertEquals("Night snack", Logic.guessMeal(Logic.MEALS, LocalTime.of(23, 15)))
        assertEquals("Dinner", Logic.guessMeal(emptyList(), LocalTime.of(20, 0)))
    }

    @Test fun scaledUsualKeepsPortionTextAndMath() {
        val item = Logic.scaled(u("Roti", "Dinner").copy(quantity = "2 rotis", carbs_g = 33.3), 1.5, "Dinner")
        assertEquals(150.0, item.kcal!!, 1e-9)
        assertEquals(50.0, item.carbs_g!!, 0.051)
        assertEquals("1.5 × 2 rotis", item.quantity)
    }

    @Test fun weeklyMeansUseFinishedFoodDaysOnly() {
        val rows = listOf(
            DailyRow("2026-12-14", 2000.0, 140.0, true, 2500.0, 8000.0),   // Monday
            DailyRow("2026-12-15", 900.0, 40.0, false, 2300.0, 6000.0),    // unfinished: excluded from food
            DailyRow("2026-12-21", 2200.0, 120.0, true, null, null),        // next Monday
        )
        val weeks = Logic.byWeek(rows)
        assertEquals(listOf("2026-12-14", "2026-12-21"), weeks.map { it.start })
        assertEquals(2000.0, weeks[0].kcal!!, 1e-9)
        assertEquals(2400.0, weeks[0].burn!!, 1e-9)
        assertEquals(7000.0, weeks[0].steps!!, 1e-9)
    }

    @Test fun calendarStatus() {
        val goal = Goal(kcal_min = 2000.0, kcal_max = 2200.0, protein_g_min = 130.0)
        assertEquals(2, Logic.dayStatus(DailyRow("d", 2100.0, 135.0, true), "both", goal, 10000.0))
        assertEquals(1, Logic.dayStatus(DailyRow("d", 2500.0, 135.0, true), "both", goal, 10000.0))
        assertEquals(0, Logic.dayStatus(DailyRow("d", 2500.0, 100.0, true), "both", goal, 10000.0))
        assertNull(Logic.dayStatus(DailyRow("d", 2100.0, 135.0, false), "both", goal, 10000.0))
        assertEquals(2, Logic.dayStatus(DailyRow("d", steps = 12000.0), "steps", goal, 10000.0))
    }

    @Test fun units() {
        assertEquals(176.37, Logic.fromKg(80.0, "lb"), 0.01)
        assertEquals(80.0, Logic.toKg(Logic.fromKg(80.0, "lb"), "lb"), 1e-9)
        assertEquals(35.43, Logic.fromCm(90.0, "in"), 0.01)
    }
}
