import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from bodycontext.daily_log import parse_daily_log
from bodycontext.connectors import fetch_sheets

HEADERS = ["Date", "Meal", "Food", "Quantity", "Calories", "Protein (g)", "Carbs (g)", "Fat (g)", "Status"]
MAPPING = {"date": "Date", "food": "Food", "status": "Status", "kcal": "Calories", "protein_g": "Protein (g)", "carbs_g": "Carbs (g)", "fat_g": "Fat (g)"}
BLUE = {"red": 74/255, "green": 134/255, "blue": 232/255}


def cells(values, blue=False):
    result = []
    for value in values:
        kind = "numberValue" if isinstance(value, (int, float)) else "stringValue"
        cell = {"effectiveValue": {kind: value}} if value != "" else {}
        if blue:
            cell["effectiveFormat"] = {"backgroundColorStyle": {"rgbColor": BLUE}}
        result.append(cell)
    return {"values": result}


def meal(day="2026-09-20", status="Consumed", kcal=100, protein=10, blue=False):
    return cells([day, "Snack", "Example food", "1", kcal, protein, 12.3456, 3, status], blue)


def separator(day=""):
    return cells([day]+[""]*8, True)


def grid(*rows):
    return {"sheets": [{"data": [{"startRow": 2, "rowData": [cells(HEADERS, True), *rows]}]}]}


def parse(*rows, today="2026-09-24"):
    return parse_daily_log(grid(*rows), MAPPING, today)


class MealLogTests(unittest.TestCase):
    def test_group_dates_sum_precision_and_skip_unconsumed(self):
        rows = parse(meal(), meal(), meal(status="Skipped", kcal=999), separator())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["kcal"], 200)
        self.assertEqual(rows[0]["carbs_g"], 24.6912)
        self.assertEqual(rows[0]["consumed_items"], 2)
        self.assertEqual(rows[0]["source_rows"], [4, 5])
        self.assertTrue(rows[0]["complete"])
        self.assertEqual(rows[0]["completion_basis"], "inferred_from_blue_separator")

    def test_today_stays_open_even_with_separator(self):
        row = parse(meal("2026-09-24"), separator())[0]
        self.assertFalse(row["complete"])
        self.assertEqual(row["completion_basis"], "open_current_or_future_day")

    def test_latest_day_without_separator_stays_unconfirmed(self):
        row = parse(meal())[0]
        self.assertFalse(row["complete"])
        self.assertEqual(row["completion_basis"], "no_closing_separator")

    def test_date_change_alone_does_not_claim_complete(self):
        rows = parse(meal(), meal("2026-09-21"), separator())
        self.assertFalse(rows[0]["complete"])
        self.assertTrue(rows[1]["complete"])

    def test_plain_blank_row_is_not_blue_separator(self):
        self.assertFalse(parse(meal(), cells([""]*9))[0]["complete"])

    def test_highlighted_food_row_is_not_a_separator(self):
        row = parse(meal(), meal(blue=True))[0]
        self.assertEqual(row["kcal"], 200)
        self.assertFalse(row["complete"])

    def test_late_added_food_reopens_previously_closed_day(self):
        row = parse(meal(), separator(), meal())[0]
        self.assertEqual(row["kcal"], 200)
        self.assertFalse(row["complete"])

    def test_google_serial_dates_and_repeated_headers(self):
        rows = parse(meal(46213), cells(HEADERS, True), separator())
        self.assertEqual(rows[0]["date"], "2026-07-10")
        self.assertTrue(rows[0]["complete"])

    def test_missing_calories_keep_total_unknown(self):
        row = parse(meal(), meal(kcal=""), separator())[0]
        self.assertIsNone(row["kcal"])
        self.assertEqual(row["protein_g"], 20)
        self.assertFalse(row["complete"])

    def test_missing_date_can_inherit_only_within_block(self):
        self.assertEqual(parse(meal(), meal(""), separator())[0]["kcal"], 200)
        with self.assertRaisesRegex(ValueError, "unambiguous date"):
            parse(meal(), separator(), meal(""))

    def test_dated_separator_can_start_next_block(self):
        rows = parse(meal(), separator("2026-09-21"), meal(""), separator())
        self.assertEqual([r["date"] for r in rows], ["2026-09-20", "2026-09-21"])
        self.assertTrue(all(r["complete"] for r in rows))

    def test_reject_unknown_status_and_totals(self):
        with self.assertRaisesRegex(ValueError, "Status"):
            parse(meal(status=""), separator())
        with self.assertRaises(ValueError):
            parse(meal(), cells(["2026-09-20", "", "", "", 999, 99, 9, 9, ""]))

    @patch("bodycontext.connectors.request_json")
    def test_connector_reads_grid_formats_with_existing_read_scope(self, request):
        request.return_value = grid(meal(), separator())
        cfg = {"timezone": "America/Los_Angeles", "sheets": {"spreadsheet_id": "test_id", "nutrition_input": "meal_log",
               "nutrition_range": "'Daily Log'!A3:I", "nutrition_columns": MAPPING, "body_range": None}}
        result = fetch_sheets(cfg, "test_token", today="2026-09-24")
        self.assertTrue(result["nutrition"][0]["complete"])
        parsed = urlsplit(request.call_args.args[0])
        self.assertEqual(parsed.path, "/v4/spreadsheets/test_id")
        params = parse_qs(parsed.query)
        self.assertEqual(params["ranges"], ["'Daily Log'!A3:I"])
        self.assertIn("effectiveFormat", params["fields"][0])


if __name__ == "__main__":
    unittest.main()
