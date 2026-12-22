import unittest

from bodycontext.usuals import build, for_prompt, key


def entry(food, day, kcal=100, protein=10, status="Consumed", qty="1"):
    return {"food": food, "date": day, "status": status, "quantity": qty, "meal": "Snack",
            "kcal": kcal, "protein_g": protein, "carbs_g": 1, "fat_g": 1, "fiber_g": None, "sugar_g": None, "sodium_mg": None}


class UsualsTests(unittest.TestCase):
    def test_name_variants_group_together(self):
        self.assertEqual(key("Dave's Killer Bread 21 Whole Grains & Seeds"), key("Dave's Killer Bread 21 Whole Grains and Seeds"))
        self.assertEqual(key("Franco rotis"), key("Franco roti"))
        self.assertNotEqual(key("Almonds"), key("Walnuts"))

    def test_latest_values_win_and_one_offs_skipped(self):
        rows = [entry("Coffee with milk", "2026-11-01", kcal=120), entry("coffee with milk", "2026-12-19", kcal=155, qty="310 ml"),
                entry("Wedding cake", "2026-12-01"), entry("Almonds", "2026-12-18", status="Skipped"), entry("Almonds", "2026-12-19", status="Skipped")]
        usual = build(rows, "2026-12-20")
        self.assertEqual([u["food"] for u in usual], ["coffee with milk"])
        self.assertEqual((usual[0]["kcal"], usual[0]["quantity"], usual[0]["times"]), (155, "310 ml", 2))
        self.assertIn("coffee with milk | 310 ml | 155 kcal, 10 g protein", for_prompt(usual))

    def test_recent_foods_rank_higher(self):
        old = [entry("Old cereal", f"2026-0{m}-01") for m in range(1, 6)]
        new = [entry("New yogurt", f"2026-12-1{d}") for d in range(3)]
        self.assertEqual(build(old + new, "2026-12-20")[0]["food"], "New yogurt")


if __name__ == "__main__":
    unittest.main()
