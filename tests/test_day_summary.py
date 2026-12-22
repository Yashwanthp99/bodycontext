import unittest
from unittest.mock import patch

from bodycontext import meal_sheet, usuals
from bodycontext.meal_sheet import app_note, delete_requests, edit_requests, find_entry, open_ranges, summary_requests

CONFIG = {"sheets": {"spreadsheet_id": "s", "nutrition_range": "'Daily Log'!A3:J"}}
INDEXES = {"date": 0, "meal": 1, "food": 2, "quantity": 3, "kcal": 4, "protein_g": 5, "carbs_g": 6, "fat_g": 7, "status": 8, "notes": 9}


def entry(row, day, food, **kw):
    return {"row": row, "date": day, "food": food, "meal": "Snack", "quantity": "1", "status": "Consumed", "notes": "",
            "kcal": 100, "protein_g": 5, "carbs_g": 1, "fat_g": 1,
            "fiber_g": None, "sugar_g": None, "sodium_mg": None, **kw}


def layout(entries, next_row=None):
    return {"sheet_id": 7, "start_col": 0, "indexes": INDEXES, "entries": entries,
            "next_row": next_row or max(e["row"] for e in entries)}


# The Dec 19 block exactly as it sits in the real sheet (title in L at the day's first row).
def block(title_row, day="2026,12,19", end=2023):
    m = title_row + 3
    r = f"$A$4:$A${end}"
    return {
        title_row: ["December 19, 2026 Summary", "", "", "", ""],
        title_row + 1: ["", "", "", "Calorie Target", "2,100–2,400 kcal"],
        title_row + 2: ["Metric", "Total", "Protein Target", "130–160 g"],
        title_row + 3: ["Calories", f'=SUMIFS($E$4:$E${end},{r},DATE({day}),$I$4:$I${end},"Consumed")', "Calorie Comparison",
                        f'=IF(AND(M{m}>=2100,M{m}<=2400),"Within target","Below target by "&ROUND(2100-M{m},0)&" kcal")'],
        title_row + 4: ["Protein", f'=SUMIFS($F$4:$F${end},{r},DATE({day}),$I$4:$I${end},"Consumed")', "Goal Score",
                        f"=ROUND(50*MIN(M{m}/2100,1)+50*MIN(M{m + 1}/130,1),0)"],
        title_row + 5: ["Items", f'=COUNTIFS({r},DATE({day}),$I$4:$I${end},"Consumed")', "Score Basis", "50% calories + 50% protein"],
    }


def values_from(rows, first=4):
    last = max(rows)
    return [rows.get(r, []) for r in range(first, last + 1)]


def written(requests):
    """{(row, col): value} from our updateCells requests (1-based row, 0-based col from L)."""
    out = {}
    for req in requests:
        if "updateCells" in req:
            r = req["updateCells"]["range"]
            v = req["updateCells"]["rows"][0]["values"][0]["userEnteredValue"]
            out[(r["startRowIndex"] + 1, r["startColumnIndex"] - 11)] = next(iter(v.values()))
    return out


class SummaryBlockTests(unittest.TestCase):
    def test_open_ranges_keeps_text_and_other_refs(self):
        f = '=SUMIFS($E$4:$E$2036,$A$4:$A$2036,DATE(2026,12,20),$I$4:$I$2036,"$E$4:$E$9 stays")'
        self.assertEqual(open_ranges(f), '=SUMIFS($E$4:$E,$A$4:$A,DATE(2026,12,20),$I$4:$I,"$E$4:$E$9 stays")')

    def test_existing_block_gets_open_ranges(self):
        lay = layout([entry(2018, "2026-12-19", "Coffee"), entry(2024, "2026-12-19", "Peanuts")])
        with patch.object(meal_sheet, "sheet_values", return_value=values_from(block(2018))) as fetch:
            requests, note = summary_requests("t", CONFIG, lay, "2026-12-19", 2018)
        self.assertEqual(fetch.call_args.args[3:], ("SERIAL_NUMBER", "FORMULA"))
        self.assertIsNone(note)
        cells = written(requests)
        self.assertEqual(len(cells), 3)  # the three SUMIFS/COUNTIFS cells; nothing else rewritten
        self.assertIn("$E$4:$E,", cells[(2021, 1)])
        self.assertNotIn("2023", "".join(cells.values()))

    def test_new_day_copies_newest_block_with_shifted_refs(self):
        rows = block(2018)
        lay = layout([entry(2018, "2026-12-19", "Coffee"), entry(2030, "2026-12-21", "Coffee")], next_row=2031)
        with patch.object(meal_sheet, "sheet_values", return_value=values_from(rows)):
            requests, note = summary_requests("t", CONFIG, lay, "2026-12-21", 2030)
        self.assertIsNone(note)
        self.assertEqual(requests[0]["copyPaste"]["pasteType"], "PASTE_FORMAT")
        self.assertEqual(requests[0]["copyPaste"]["destination"]["startRowIndex"], 2029)
        cells = written(requests)
        self.assertEqual(cells[(2030, 0)], "December 21, 2026 Summary")
        self.assertEqual(cells[(2033, 1)], '=SUMIFS($E$4:$E,$A$4:$A,DATE(2026,12,21),$I$4:$I,"Consumed")')
        self.assertEqual(cells[(2033, 3)], '=IF(AND(M2033>=2100,M2033<=2400),"Within target","Below target by "&ROUND(2100-M2033,0)&" kcal")')
        self.assertEqual(cells[(2034, 3)], "=ROUND(50*MIN(M2033/2100,1)+50*MIN(M2034/130,1),0)")
        self.assertEqual(cells[(2031, 4)], "2,100–2,400 kcal")

    def test_never_overwrites_cells_in_use(self):
        rows = block(2018)
        rows[2032] = ["something the user typed"]
        lay = layout([entry(2018, "2026-12-19", "Coffee")], next_row=2031)
        with patch.object(meal_sheet, "sheet_values", return_value=values_from(rows)):
            requests, note = summary_requests("t", CONFIG, lay, "2026-12-21", 2030)
        self.assertEqual(requests, [])
        self.assertIn("already in use", note)


class EditDeleteTests(unittest.TestCase):
    def test_find_entry_refuses_a_changed_row(self):
        lay = layout([entry(10, "2026-12-20", "Banana")])
        self.assertEqual(find_entry(lay, 10, "2026-12-20", "Banana")["food"], "Banana")
        with self.assertRaises(ValueError):
            find_entry(lay, 10, "2026-12-20", "Almonds")

    def test_edit_leaves_date_alone_and_tags_note(self):
        lay = layout([entry(10, "2026-12-20", "Banana", notes="Medium estimate.")])
        item = meal_sheet.clean_item({"food": "Banana", "kcal": 120, "protein_g": 1.5, "fat_g": None, "meal": "Snack"})
        reqs = edit_requests(lay, lay["entries"][0], item)
        cols = {r["updateCells"]["range"]["startColumnIndex"]: r["updateCells"]["rows"][0]["values"][0] for r in reqs}
        self.assertNotIn(0, cols)  # date column untouched
        self.assertEqual(cols[4]["userEnteredValue"]["numberValue"], 120)
        self.assertEqual(cols[7], {})  # cleared fat
        self.assertEqual(cols[9]["userEnteredValue"]["stringValue"], "Medium estimate. · Edited in BodyContext app")

    def test_delete_moves_later_rows_of_that_day_up(self):
        lay = layout([entry(10, "2026-12-20", "A"), entry(11, "2026-12-20", "B"), entry(12, "2026-12-20", "C"),
                      entry(14, "2026-12-21", "D")])
        (req,) = delete_requests(lay, lay["entries"][0])
        cut = req["cutPaste"]
        self.assertEqual((cut["source"]["startRowIndex"], cut["source"]["endRowIndex"]), (10, 12))  # rows 11-12
        self.assertEqual(cut["destination"]["rowIndex"], 9)
        self.assertEqual(cut["source"]["endColumnIndex"], 10)  # A:J only, never the summary columns
        (req,) = delete_requests(lay, lay["entries"][2])
        self.assertEqual(req["updateCells"]["range"]["startRowIndex"], 11)

    def test_app_note(self):
        self.assertEqual(app_note({"source": "label", "notes": "1 serving"}), "Logged via BodyContext app (read from a nutrition label photo). 1 serving")
        self.assertEqual(app_note({"source": "usual", "factor": 1.5, "notes": "x"}), "Logged via BodyContext app (your usual × 1.5).")
        self.assertEqual(app_note({}), "Logged via BodyContext app (values entered by you).")


class UsualGroupTests(unittest.TestCase):
    def test_groups_and_recency(self):
        rows = [entry(1, "2026-11-01", "ON whey", meal="Supplement")] * 10 + \
               [entry(2, "2026-12-18", "Kirkland whey", meal="Protein shake")] * 3 + \
               [entry(3, "2026-12-19", "Pesarattu", meal="Breakfast / Brunch")] * 2
        out = usuals.build(rows, "2026-12-20")
        self.assertEqual([u["food"] for u in out][:2], ["Kirkland whey", "Pesarattu"])
        self.assertEqual({u["food"]: u["group"] for u in out},
                         {"Kirkland whey": "Protein shake", "ON whey": "Protein shake", "Pesarattu": "Breakfast"})


class UsualPortionTests(unittest.TestCase):
    def test_scaled_one_off_does_not_replace_usual_portion(self):
        rows = [entry(1, "2026-12-18", "Franco roti", quantity="2 rotis", kcal=320, fiber_g=None, sugar_g=None, sodium_mg=None),
                entry(2, "2026-12-19", "Franco roti", quantity="2 rotis", kcal=320, fiber_g=None, sugar_g=None, sodium_mg=None),
                entry(3, "2026-12-20", "Franco roti", quantity="2 × 2 rotis", kcal=640, fiber_g=None, sugar_g=None, sodium_mg=None,
                      notes="Logged via BodyContext app (your usual × 2).")]
        (u,) = usuals.build(rows, "2026-12-20")
        self.assertEqual((u["quantity"], u["kcal"], u["times"]), ("2 rotis", 320, 3))


if __name__ == "__main__":
    unittest.main()


class UsualsEvolveTests(unittest.TestCase):
    def test_new_daily_food_takes_over_within_days(self):
        from datetime import date, timedelta
        start = date(2026, 12, 1)
        rows = [entry(1, (start + timedelta(days=i)).isoformat(), "ON whey", meal="Supplement") for i in range(20)]
        new = [entry(2, (start + timedelta(days=20 + i)).isoformat(), "Kirkland whey", meal="Supplement") for i in range(10)]
        def ranked(days):
            return [u["food"] for u in usuals.build(rows + new[:days], (start + timedelta(days=19 + days)).isoformat())]
        self.assertEqual(ranked(2)[:2], ["ON whey", "Kirkland whey"])  # in Quick Add (top 2 per meal) on day 2
        self.assertEqual(ranked(7)[0], "Kirkland whey")  # first after a week, even after 20 days of the old one


class RecipeTests(unittest.TestCase):
    def test_portion_is_exact_share_of_ingredients(self):
        from bodycontext.meal_ai import apply_recipe
        ing = lambda name, kcal, p: {"name": name, "amount": "x", "kcal": kcal, "protein_g": p, "carbs_g": 1, "fat_g": 1, "fiber_g": None}
        item = {"food": "Paneer butter masala", "kcal": 999, "protein_g": 1, "carbs_g": 1, "fat_g": 1, "fiber_g": 2, "notes": "", "source": "estimate",
                "recipe": {"ingredients": [ing("Paneer", 1180, 72), ing("Oil", 240, 0), ing("Butter", 143, 0.2)],
                           "batch_cooked_g": 1000, "portion_fraction": 0.2, "yield_note": "Assumed ~1 kg cooked."}}
        out = apply_recipe(item)
        self.assertEqual((out["kcal"], out["protein_g"], out["carbs_g"]), (312.6, 14.4, 0.6))
        self.assertEqual(out["fiber_g"], 2)  # no ingredient gave fiber: keep the model's value
        self.assertTrue(out["notes"].startswith("Batch ≈ 1563 kcal / 72.2 g protein, ~1000 g cooked"))
        self.assertIsNone(apply_recipe({"food": "Banana", "recipe": None})["recipe"])
