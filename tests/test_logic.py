import unittest
from datetime import date, timedelta
from unittest.mock import patch

from bodycontext import usuals
from bodycontext.foods import clean_item


def entry(n, day, food, meal="Lunch", quantity="1 serving", kcal=100, notes="", **extra):
    return {"id": str(n), "date": day, "food": food, "meal": meal, "quantity": quantity, "status": "Consumed",
            "kcal": kcal, "protein_g": 10, "carbs_g": 5, "fat_g": 2, "fiber_g": 1, "sugar_g": 0, "sodium_mg": 5,
            "notes": notes, **extra}


class UsualsTests(unittest.TestCase):
    def test_groups_and_recency(self):
        rows = [entry(1, "2026-11-01", "ON whey", meal="Supplement")] * 10 + \
               [entry(2, "2026-12-18", "Kirkland whey", meal="Protein shake")] * 3 + \
               [entry(3, "2026-12-19", "Pesarattu", meal="Breakfast / Brunch")] * 2
        out = usuals.build(rows, "2026-12-20")
        self.assertEqual([u["food"] for u in out][:2], ["Kirkland whey", "Pesarattu"])
        self.assertEqual({u["food"]: u["group"] for u in out},
                         {"Kirkland whey": "Other", "ON whey": "Other", "Pesarattu": "Brunch"})

    def test_scaled_one_off_does_not_replace_usual_portion(self):
        once = clean_item({**entry(3, "2026-12-20", "Franco roti", quantity="2 × 2 rotis", kcal=640), "source": "usual", "factor": 2})
        rows = [entry(1, "2026-12-18", "Franco roti", quantity="2 rotis", kcal=320),
                entry(2, "2026-12-19", "Franco roti", quantity="2 rotis", kcal=320), {**once, "date": "2026-12-20"}]
        (u,) = usuals.build(rows, "2026-12-20")
        self.assertEqual((u["quantity"], u["kcal"], u["times"]), ("2 rotis", 320, 3))

    def test_new_daily_food_takes_over_within_days(self):
        start = date(2026, 12, 1)
        rows = [entry(1, (start + timedelta(days=i)).isoformat(), "ON whey", meal="Supplement") for i in range(20)]
        new = [entry(2, (start + timedelta(days=20 + i)).isoformat(), "Kirkland whey", meal="Supplement") for i in range(10)]
        def ranked(days):
            return [u["food"] for u in usuals.build(rows + new[:days], (start + timedelta(days=19 + days)).isoformat())]
        self.assertEqual(ranked(2)[:2], ["ON whey", "Kirkland whey"])
        self.assertEqual(ranked(7)[0], "Kirkland whey")


class FoodItemTests(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(clean_item({"food": " Toast ", "meal": "Breakfast", "kcal": "120.04", "protein_g": 4})["kcal"], 120.0)
        self.assertEqual(clean_item({"food": "Water", "meal": "Lunch", "status": "planned"})["status"], "Planned")
        for bad in ({"food": ""}, {"food": "x", "kcal": -1, "protein_g": 1}, {"food": "x", "kcal": 10},
                    {"food": "x", "kcal": "abc", "protein_g": 1}, {"food": "x", "status": "eaten", "kcal": 1, "protein_g": 1}, "nope"):
            with self.assertRaises(ValueError):
                clean_item(bad)


class RecipeTests(unittest.TestCase):
    def test_portion_is_exact_share_of_ingredients(self):
        from bodycontext.meal_ai import apply_recipe
        ing = lambda name, kcal, p: {"name": name, "amount": "x", "kcal": kcal, "protein_g": p, "carbs_g": 1, "fat_g": 1, "fiber_g": None}
        item = {"food": "Paneer butter masala", "kcal": 999, "protein_g": 1, "carbs_g": 1, "fat_g": 1, "fiber_g": 2, "notes": "", "source": "estimate",
                "recipe": {"ingredients": [ing("Paneer", 1180, 72), ing("Oil", 240, 0), ing("Butter", 143, 0.2)],
                           "batch_cooked_g": 1000, "portion_fraction": 0.2, "yield_note": "Assumed ~1 kg cooked."}}
        out = apply_recipe(item)
        self.assertEqual((out["kcal"], out["protein_g"], out["carbs_g"]), (312.6, 14.4, 0.6))
        self.assertEqual(out["fiber_g"], 2)
        self.assertTrue(out["notes"].startswith("Batch ≈ 1563 kcal / 72.2 g protein, ~1000 g cooked"))
        self.assertIsNone(apply_recipe({"food": "Banana", "recipe": None})["recipe"])


class BodyCompositionTests(unittest.TestCase):
    def test_merge_and_lean_mass(self):
        from bodycontext.core import body_composition
        mine = {"2026-12-01": {"weight_kg": 80, "body_fat_pct": 20},
                "2026-12-05": {"weight_kg": None, "body_fat_pct": 19},
                "2026-12-20": {"weight_kg": 78, "body_fat_pct": None}}
        fitbit = {"2026-12-01": {"fitbit_weight_kg": 81, "fitbit_body_fat_pct": 25},
                  "2026-12-03": {"fitbit_weight_kg": 79.5},
                  "2026-12-10": {"fitbit_body_fat_pct": 18, "steps": 9000}}
        rows = {r["date"]: r for r in body_composition(mine, fitbit)}
        self.assertEqual(rows["2026-12-01"], {"date": "2026-12-01", "weight_kg": 80, "body_fat_pct": 20, "source": "you",
                                              "fat_mass_kg": 16.0, "lean_mass_kg": 64.0})
        self.assertEqual(rows["2026-12-05"]["lean_mass_kg"], round(79.5 - 79.5 * .19, 2))
        self.assertEqual(rows["2026-12-03"]["source"], "fitbit")
        self.assertIsNone(rows["2026-12-10"]["lean_mass_kg"])

    def test_fitbit_scale_parse(self):
        from bodycontext import connectors
        weight = [{"weight": {"weightGrams": 78400, "sampleTime": {"physicalTime": "2026-12-20T15:00:00Z", "utcOffset": "-28800s"}}},
                  {"weight": {"weightGrams": 78100, "sampleTime": {"physicalTime": "2026-12-20T16:00:00Z", "utcOffset": "-28800s",
                                                                   "civilTime": {"date": {"year": 2026, "month": 12, "day": 20}}}}},
                  {"weight": {"weightGrams": 77000, "sampleTime": {"physicalTime": "2026-11-01T16:00:00Z", "utcOffset": "0s"}}}]
        fat = [{"bodyFat": {"percentage": 21.5, "sampleTime": {"physicalTime": "2026-12-21T06:00:00Z", "utcOffset": "-28800s"}}}]
        with patch.object(connectors, "pages", side_effect=[iter(weight), iter(fat)]):
            rows = connectors.fetch_body_metrics("t", "2026-12-01", "2026-12-22")
        self.assertEqual(rows, [{"date": "2026-12-20", "fitbit_weight_kg": 78.1, "fitbit_body_fat_pct": 21.5}])


if __name__ == "__main__":
    unittest.main()


class MealTests(unittest.TestCase):
    def test_clear_names_map_directly(self):
        from bodycontext.meals import canonical
        cases = {"breakfast": "Breakfast", "Breakfast / Beverage": "Breakfast", "Breakfast / Brunch": "Brunch",
                 "Late-night snack": "Night snack", "Lunch side": "Lunch", "Dinner / Oil": "Dinner", "Planned dinner": "Dinner",
                 "Morning snack": "Morning snack", "Evening": "Evening snack", "Snack": None, "Lunch + Dinner": None, "Beverage": None}
        self.assertEqual({k: canonical(k) for k in cases}, cases)

    def test_vague_names_are_placed_by_position(self):
        from bodycontext.meals import assign_day
        day = ["Beverage", "Snack", "Lunch", "Lunch", "Snack", "Supplement", "Snack", "Dinner", "Dessert"]
        self.assertEqual(assign_day(day), ["Morning snack", "Morning snack", "Lunch", "Lunch", "Evening snack",
                                           "Evening snack", "Evening snack", "Dinner", "Night snack"])
        self.assertEqual(assign_day(["Beverage", "Breakfast", "Breakfast", "Snack", "Meal", "Dinner side", "Dinner"]),
                         ["Breakfast", "Breakfast", "Breakfast", "Morning snack", "Lunch", "Dinner", "Dinner"])
        self.assertEqual(assign_day(["Lunch", "Meal / Side", "Lunch + Dinner"]), ["Lunch", "Lunch", "Dinner"])

    def test_new_entries_must_use_a_known_meal(self):
        from bodycontext.foods import clean_item
        self.assertEqual(clean_item({"food": "Tea", "meal": "evening snack", "kcal": 5, "protein_g": 0})["meal"], "Evening snack")
        with self.assertRaises(ValueError):
            clean_item({"food": "Tea", "meal": "Beverage", "kcal": 5, "protein_g": 0})
