"""Offline tests for the eval scoring and the labelled dataset (no model calls)."""
import unittest
from pathlib import Path

from evals.scoring import TOLERANCE, load_cases, regressions, score_case, summarize, within

CASES = load_cases(Path(__file__).parent.parent / "evals" / "foods.jsonl")


def item(kcal, protein, source="estimate", **extra):
    return {"food": "x", "quantity": "1", "kcal": kcal, "protein_g": protein, "carbs_g": 1, "fat_g": 1, "source": source, **extra}


class DatasetTests(unittest.TestCase):
    def test_fifty_unique_well_formed_cases(self):
        self.assertEqual(len(CASES), 50)
        self.assertEqual(len({c["id"] for c in CASES}), 50)
        for c in CASES:
            self.assertTrue(c["input"] and c["ref"], c["id"])
            if c.get("expect") == "refuse":
                self.assertEqual(c["category"], "refusal")
            else:
                self.assertIn(c["category"], TOLERANCE, c["id"])
                self.assertGreaterEqual(c["kcal"], 0)
                self.assertGreaterEqual(c["protein_g"], 0)

    def test_stress_set_is_well_formed(self):
        stress = load_cases(Path(__file__).parent.parent / "evals" / "stress.jsonl")
        self.assertEqual(len({c["id"] for c in stress}), len(stress))
        for c in stress:
            self.assertEqual((c["category"], c["context"]), ("stress", "long"), c["id"])
            self.assertGreater(c["kcal"], 0)

    def test_usual_cases_carry_their_usual_foods(self):
        for c in CASES:
            if c["category"] == "usual":
                self.assertTrue(c["usuals"] and c["expect_source"] == "usual", c["id"])


class ScoringTests(unittest.TestCase):
    banana = {"id": "b", "category": "generic", "input": "banana", "kcal": 105, "protein_g": 1.3}

    def test_within_uses_relative_tolerance_or_floor(self):
        self.assertTrue(within(118, 105, 0.15, 20))   # 13 off, floor 20
        self.assertFalse(within(130, 105, 0.15, 10))  # 25 off > max(15.75, 10)
        self.assertTrue(within(2.5, 0.5, 0.2, 2))     # tiny reference saved by the floor
        self.assertFalse(within(None, 105, 0.15, 20))

    def test_multi_item_totals_are_summed(self):
        r = score_case({**self.banana, "kcal": 300, "protein_g": 20}, [item(150, 10), item(160, 11)])
        self.assertTrue(r["passed"])
        self.assertEqual(r["pred"], {"kcal": 310, "protein_g": 21})

    def test_null_required_field_fails(self):
        r = score_case(self.banana, [{**item(105, 1.3), "carbs_g": None}])
        self.assertFalse(r["passed"])
        self.assertEqual(r["nulls"], 1)

    def test_usual_must_come_from_usual(self):
        case = {"id": "u", "category": "usual", "input": "my coffee", "kcal": 155, "protein_g": 16.8, "expect_source": "usual"}
        self.assertTrue(score_case(case, [item(155, 16.8, "usual")])["passed"])
        self.assertFalse(score_case(case, [item(155, 16.8, "estimate")])["passed"])

    def test_refusals(self):
        case = {"id": "r", "category": "refusal", "input": "code", "expect": "refuse"}
        self.assertTrue(score_case(case, refused=True)["passed"])
        self.assertFalse(score_case(case, [item(1, 1)])["passed"])
        self.assertFalse(score_case(self.banana, refused=True)["passed"])

    def test_summary_and_regressions(self):
        rows = [dict(score_case(self.banana, [item(105, 1.3)]), latency_s=1.0),
                dict(score_case(self.banana, [item(200, 1.3)]), latency_s=3.0)]
        s = summarize(rows)
        self.assertEqual(s["overall"]["pass_rate"], 50.0)
        self.assertEqual(s["overall"]["latency_p50_s"], 2.0)
        better = {"overall": {**s["overall"], "pass_rate": 90.0}}
        self.assertTrue(regressions(s, better))
        self.assertEqual(regressions(s, s), [])


if __name__ == "__main__":
    unittest.main()
