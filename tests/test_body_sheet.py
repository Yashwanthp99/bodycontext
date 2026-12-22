import unittest
from unittest.mock import patch

from bodycontext import body_sheet
from bodycontext.connectors import APIError, fetch_sheets

CONFIG = {"timezone": "America/Los_Angeles", "sheets": {
    "spreadsheet_id": "sheet123", "nutrition_range": None, "body_range": "'Body'!A:D",
    "body_columns": {"date": "date", "weight_kg": "weight_kg", "waist_cm": "waist_cm", "body_fat_pct": "body_fat_pct"}}}
HEADER = ["date", "weight_kg", "waist_cm"]  # a tab created before body fat existed


class BodySheetTests(unittest.TestCase):
    def test_clean_validates(self):
        self.assertEqual(body_sheet.clean("2026-12-20", "78.456", "", "2026-12-20"),
                         {"date": "2026-12-20", "weight_kg": 78.46, "waist_cm": None, "body_fat_pct": None})
        self.assertEqual(body_sheet.clean("2026-12-20", None, None, "2026-12-20", "18.25")["body_fat_pct"], 18.25)
        for bad in (("2026-12-21", 78, None), ("2026-12-20", None, None), ("2026-12-20", 7.8, None), ("2026-12-20", 78, 400)):
            with self.assertRaises(ValueError):
                body_sheet.clean(*bad, "2026-12-20")
        for fat in (2, 75):
            with self.assertRaises(ValueError):
                body_sheet.clean("2026-12-20", 78, None, "2026-12-20", fat)

    def test_new_date_appends_after_last_row(self):
        values = [HEADER, ["2026-12-18", 78.2, ""], [46375, 78.0, 88]]  # second date is a Sheets serial (2026-12-19)
        with patch.object(body_sheet, "sheet_values", return_value=values), \
             patch.object(body_sheet, "request_json") as put:
            saved = body_sheet.save("t", CONFIG, {"date": "2026-12-20", "weight_kg": 77.9, "waist_cm": None})
        self.assertEqual(saved["row"], 4)
        self.assertFalse(saved["updated"])
        self.assertEqual(put.call_args.kwargs["method"], "PUT")
        self.assertEqual(put.call_args.kwargs["body"]["values"], [["2026-12-20", 77.9, "", ""]])
        self.assertIn("A4%3AD4", put.call_args.args[0])

    def test_same_date_updates_and_keeps_other_value(self):
        values = [HEADER + ["body_fat_pct"], ["2026-12-20", 78.2, 88.5, 19.5]]
        with patch.object(body_sheet, "sheet_values", return_value=values), \
             patch.object(body_sheet, "request_json") as put:
            saved = body_sheet.save("t", CONFIG, {"date": "2026-12-20", "weight_kg": 77.8, "waist_cm": None, "body_fat_pct": None})
        self.assertTrue(saved["updated"])
        self.assertEqual(saved["row"], 2)
        self.assertEqual(put.call_args.kwargs["body"]["values"], [["2026-12-20", 77.8, 88.5, 19.5]])

    def test_old_three_column_tab_gets_body_fat_header(self):
        with patch.object(body_sheet, "request_json", return_value={"sheets": [{"properties": {"title": "Body"}}]}) as rq, \
             patch.object(body_sheet, "sheet_values", return_value=[HEADER]):
            self.assertFalse(body_sheet.ensure_tab("t", CONFIG))
        self.assertEqual(rq.call_args.kwargs["body"]["values"], [["body_fat_pct"]])
        self.assertIn("D1", rq.call_args.args[0])
        with patch.object(body_sheet, "request_json", return_value={"sheets": [{"properties": {"title": "Body"}}]}) as rq, \
             patch.object(body_sheet, "sheet_values", return_value=[HEADER + ["body_fat_pct"]]):
            body_sheet.ensure_tab("t", CONFIG)
        self.assertEqual(rq.call_count, 1)  # already upgraded: only the tab lookup

    def test_missing_or_empty_body_tab_never_blocks_sync(self):
        with patch("bodycontext.connectors.sheet_values", side_effect=APIError("HTTP 400")):
            result = fetch_sheets(CONFIG, "t")
        self.assertNotIn("body", result)
        self.assertTrue(result["_warnings"])
        with patch("bodycontext.connectors.sheet_values", return_value=[HEADER]):
            self.assertEqual(fetch_sheets(CONFIG, "t")["body"], [])
        with patch("bodycontext.connectors.sheet_values", return_value=[HEADER, [46376, 77.9, ""]]):
            self.assertEqual(fetch_sheets(CONFIG, "t")["body"][0]["date"], "2026-12-20")


class BodyCompositionTests(unittest.TestCase):
    def test_merge_and_lean_mass(self):
        from bodycontext.core import body_composition
        mine = {"2026-12-01": {"weight_kg": 80, "body_fat_pct": 20},
                "2026-12-05": {"weight_kg": None, "body_fat_pct": 19},   # gym scan, no weigh-in that day
                "2026-12-20": {"weight_kg": 78, "body_fat_pct": None}}
        fitbit = {"2026-12-01": {"fitbit_weight_kg": 81, "fitbit_body_fat_pct": 25},
                  "2026-12-03": {"fitbit_weight_kg": 79.5},
                  "2026-12-10": {"fitbit_body_fat_pct": 18, "steps": 9000}}
        rows = {r["date"]: r for r in body_composition(mine, fitbit)}
        self.assertEqual(rows["2026-12-01"], {"date": "2026-12-01", "weight_kg": 80, "body_fat_pct": 20, "source": "you",
                                              "fat_mass_kg": 16.0, "lean_mass_kg": 64.0})
        self.assertEqual(rows["2026-12-05"]["lean_mass_kg"], round(79.5 - 79.5 * .19, 2))  # weight from Dec 3, 2 days away
        self.assertEqual(rows["2026-12-03"]["source"], "fitbit")
        self.assertIsNone(rows["2026-12-10"]["lean_mass_kg"])  # nearest weight is 5+ days away
        self.assertIsNone(rows["2026-12-20"]["body_fat_pct"])

    def test_fitbit_scale_parse(self):
        from bodycontext import connectors
        weight = [{"weight": {"weightGrams": 78400, "sampleTime": {"physicalTime": "2026-12-20T15:00:00Z", "utcOffset": "-28800s"}}},
                  {"weight": {"weightGrams": 78100, "sampleTime": {"physicalTime": "2026-12-20T16:00:00Z", "utcOffset": "-28800s",
                                                                   "civilTime": {"date": {"year": 2026, "month": 12, "day": 20}}}}},
                  {"weight": {"weightGrams": 77000, "sampleTime": {"physicalTime": "2026-11-01T16:00:00Z", "utcOffset": "0s"}}}]
        fat = [{"bodyFat": {"percentage": 21.5, "sampleTime": {"physicalTime": "2026-12-21T06:00:00Z", "utcOffset": "-28800s"}}}]
        with patch.object(connectors, "pages", side_effect=[iter(weight), iter(fat)]):
            rows = connectors.fetch_body_metrics("t", "2026-12-01", "2026-12-22")
        # Latest of the day wins; 06:00Z with -8h is still Dec 20 locally; Nov 1 is outside the window.
        self.assertEqual(rows, [{"date": "2026-12-20", "fitbit_weight_kg": 78.1, "fitbit_body_fat_pct": 21.5}])


if __name__ == "__main__":
    unittest.main()
