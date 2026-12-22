import copy
import unittest

from bodycontext.daily_log import parse_daily_log
from bodycontext.meal_sheet import EPOCH, build_requests, clean_item, read_layout
from test_daily_log import BLUE, HEADERS, MAPPING, cells, meal, separator

COLUMNS = {**MAPPING, "meal": "Meal", "quantity": "Quantity"}
RGB = (74, 134, 232)


def grid(*rows, row_count=100):
    return {"sheets": [{"properties": {"sheetId": 7, "title": "Daily Log", "gridProperties": {"rowCount": row_count}},
                        "data": [{"startRow": 2, "startColumn": 0, "rowData": [cells(HEADERS, True), *rows]}]}]}


def apply(sheet, requests):
    """Tiny stand-in for Sheets batchUpdate, enough to round-trip our own requests."""
    sheet = copy.deepcopy(sheet)
    block = sheet["sheets"][0]["data"][0]
    rows = block["rowData"]

    def row(index):
        local = index - block["startRow"]
        while len(rows) <= local:
            rows.append({"values": []})
        values = rows[local]["values"]
        while len(values) < len(HEADERS):
            values.append({})
        return values

    for req in requests:
        if "appendDimension" in req:
            sheet["sheets"][0]["properties"]["gridProperties"]["rowCount"] += req["appendDimension"]["length"]
        elif "repeatCell" in req:
            r = req["repeatCell"]["range"]
            for c in range(r["startColumnIndex"], r["endColumnIndex"]):
                bg = req["repeatCell"]["cell"]["userEnteredFormat"]["backgroundColor"]
                row(r["startRowIndex"])[c]["effectiveFormat"] = {"backgroundColorStyle": {"rgbColor": bg}}
        elif "copyPaste" in req:
            pass  # formats only; not needed for parsing
        elif "updateCells" in req:
            r = req["updateCells"]["range"]
            for offset, cell in enumerate(req["updateCells"]["rows"][0]["values"]):
                if "userEnteredValue" in cell:
                    row(r["startRowIndex"])[r["startColumnIndex"] + offset]["effectiveValue"] = cell["userEnteredValue"]
    return sheet


def item(**kw):
    base = {"food": "Greek yogurt", "meal": "Snack", "quantity": "200 g", "kcal": 146, "protein_g": 20, "carbs_g": 8, "fat_g": 4}
    return clean_item({**base, **kw})


class MealSheetTests(unittest.TestCase):
    def test_layout_finds_next_row_and_entries(self):
        layout = read_layout(grid(meal("2026-09-20"), separator(), meal("2026-09-21")), COLUMNS, RGB)
        self.assertEqual(layout["next_row"], 6)  # header at index 2, three rows after it
        self.assertEqual(layout["last_food_day"], "2026-09-21")
        self.assertFalse(layout["last_is_separator"])
        self.assertEqual([e["date"] for e in layout["entries"]], ["2026-09-20", "2026-09-21"])
        self.assertEqual(layout["meals_seen"], ["Snack"])

    def test_written_rows_parse_back_and_separator_closes_day(self):
        sheet = grid(meal("2026-09-20"))
        layout = read_layout(sheet, COLUMNS, RGB)
        requests, rows = build_requests(layout, "2026-09-21", [item()], RGB, close_previous=True)
        self.assertEqual(rows, [6])  # separator at row 5 (1-based), food at row 6
        sheet = apply(sheet, requests)
        layout = read_layout(sheet, COLUMNS, RGB)
        requests, _ = build_requests(layout, "2026-09-21", [], RGB, close_after=True)
        parsed = {r["date"]: r for r in parse_daily_log(apply(sheet, requests), MAPPING, "2026-09-24")}
        self.assertTrue(parsed["2026-09-20"]["complete"])
        self.assertTrue(parsed["2026-09-21"]["complete"])
        self.assertEqual(parsed["2026-09-21"]["protein_g"], 20)

    def test_date_written_as_sheet_serial(self):
        layout = read_layout(grid(meal()), COLUMNS, RGB)
        requests, _ = build_requests(layout, "2026-09-21", [item()], RGB)
        update = [r for r in requests if "updateCells" in r][0]["updateCells"]
        self.assertEqual(update["rows"][0]["values"][0]["userEnteredValue"]["numberValue"], 46286)
        self.assertEqual(46286, (__import__("datetime").date(2026, 9, 21) - EPOCH).days)

    def test_no_duplicate_separator_and_rows_added_when_full(self):
        layout = read_layout(grid(meal(), separator(), row_count=4), COLUMNS, RGB)
        self.assertTrue(layout["last_is_separator"])
        requests, _ = build_requests(layout, "2026-09-21", [item()], RGB, close_previous=True)
        self.assertEqual(sum("repeatCell" in r for r in requests), 0)
        self.assertIn("appendDimension", requests[0])

    def test_clean_item_validation(self):
        with self.assertRaises(ValueError):
            clean_item({"food": "Toast", "kcal": 100})  # consumed needs protein
        with self.assertRaises(ValueError):
            clean_item({"food": "Toast", "kcal": -5, "protein_g": 3})
        with self.assertRaises(ValueError):
            clean_item({"food": "", "kcal": 1, "protein_g": 1})
        planned = clean_item({"food": "Shake", "status": "planned"})
        self.assertEqual(planned["status"], "Planned")
        # A formula-looking name stays plain text (written as stringValue).
        self.assertEqual(clean_item({"food": "=HYPERLINK(1)", "kcal": 1, "protein_g": 1})["food"], "=HYPERLINK(1)")

    def test_optional_nutrients_summed_when_column_exists(self):
        headers = HEADERS + ["Fiber (g)"]
        rows = [cells(headers, True), cells(["2026-09-20", "Lunch", "Dal", "1 bowl", 200, 12, 30, 4, "Consumed", 8]), cells([""] * 10, True)]
        sheet = {"sheets": [{"data": [{"startRow": 2, "rowData": rows}]}]}
        parsed = parse_daily_log(sheet, {**MAPPING, "fiber_g": "Fiber (g)"}, "2026-09-24")
        self.assertEqual(parsed[0]["fiber_g"], 8)
        self.assertNotIn("fiber_g", parse_daily_log(sheet, MAPPING, "2026-09-24")[0])


if __name__ == "__main__":
    unittest.main()
