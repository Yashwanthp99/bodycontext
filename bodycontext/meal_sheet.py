"""Read, add, edit and delete food rows in the Daily Log tab.

Writes follow the existing sheet convention: one row per food item, and a
blank blue row after a day's last item marks that day as finished.
New rows go below the last used row. Edits and deletes only touch the
logged columns (A:J), so the per-day summary blocks beside them stay put.
"""
import re
from datetime import date
from urllib.parse import quote

from .connectors import request_json, sheet_grid, sheet_values
from .daily_log import MACROS, OPTIONAL_NUTRIENTS, cell_date, cell_value, is_separator

TEXT_FIELDS = ("meal", "food", "quantity", "status", "notes")
NUMBER_FIELDS = MACROS + OPTIONAL_NUTRIENTS
STATUSES = ("Consumed", "Planned", "Skipped")
EPOCH = date(1899, 12, 30)  # Google Sheets date serial origin
APP_TAG = "Logged via BodyContext app"
EDIT_TAG = "Edited in BodyContext app"
SOURCE_NOTES = {"label": "read from a nutrition label photo", "estimate": "AI estimate",
                "usual": "your usual, same values as last time", "manual": "values entered by you"}


def read_layout(grid, columns, separator_rgb):
    sheets = grid.get("sheets", [])
    if len(sheets) != 1 or len(sheets[0].get("data", [])) != 1:
        raise ValueError("Daily Log range must cover exactly one tab")
    props, block = sheets[0]["properties"], sheets[0]["data"][0]
    rows = block.get("rowData", [])
    if not rows:
        raise ValueError("Daily Log range is empty; it must start at the header row")
    header = [str(cell_value(c)).strip() for c in rows[0].get("values", [])]
    indexes = {}
    for key, label in columns.items():
        if label and header.count(label) == 1:
            indexes[key] = header.index(label)
    for key in ("date", "food", "status", *MACROS):
        if key not in indexes:
            raise ValueError(f"Daily Log header missing: {columns.get(key) or key}")
    start_row, start_col = block.get("startRow", 0), block.get("startColumn", 0)
    rgb = tuple(separator_rgb)

    entries, meals_seen = [], []
    last_used = start_row          # absolute 0-based index of the last row with content
    last_food = None               # absolute index of the last food row (format template)
    last_food_day, last_is_separator = None, False
    active_day = None
    for offset, row in enumerate(rows[1:], 1):
        cells = row.get("values", [])
        absolute = start_row + offset

        def at(key):
            index = indexes.get(key)
            return cells[index] if index is not None and index < len(cells) else {}

        if is_separator(cells, indexes, rgb):
            last_used, last_is_separator = absolute, True
            active_day = cell_date(at("date"))
            continue
        if not any(cell_value(at(k)) != "" for k in indexes):
            continue
        last_used, last_is_separator = absolute, False
        day = cell_date(at("date")) or active_day
        active_day = day
        food = str(cell_value(at("food"))).strip()
        if not food or day is None:
            continue
        last_food, last_food_day = absolute, day
        meal = str(cell_value(at("meal"))).strip()
        if meal and meal not in meals_seen:
            meals_seen.append(meal)
        entry = {"row": absolute + 1, "date": day, "food": food,
                 "meal": meal, "quantity": str(cell_value(at("quantity"))).strip(),
                 "status": str(cell_value(at("status"))).strip(), "notes": str(cell_value(at("notes"))).strip()}
        for key in NUMBER_FIELDS:
            value = cell_value(at(key)) if key in indexes else ""
            entry[key] = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        entries.append(entry)
    return {
        "sheet_id": props["sheetId"], "row_count": props.get("gridProperties", {}).get("rowCount", 0),
        "start_col": start_col, "indexes": indexes, "entries": entries, "meals_seen": meals_seen,
        "next_row": last_used + 1, "last_food_row": last_food, "last_food_day": last_food_day,
        "last_is_separator": last_is_separator, "optional_columns": [k for k in OPTIONAL_NUTRIENTS if k in indexes],
    }


def clean_item(item):
    """Validate one food row coming from the phone before it reaches the sheet."""
    food = str(item.get("food", "")).strip()
    if not food or len(food) > 200:
        raise ValueError("Each item needs a food name (up to 200 characters)")
    status = str(item.get("status") or "Consumed").strip().title()
    if status not in STATUSES:
        raise ValueError(f"Status must be one of {', '.join(STATUSES)}")
    out = {"food": food, "status": status,
           "meal": str(item.get("meal") or "").strip()[:60],
           "quantity": str(item.get("quantity") or "").strip()[:100]}
    for key in NUMBER_FIELDS:
        value = item.get(key)
        if value is None or value == "":
            out[key] = None
            continue
        value = float(value)
        if not 0 <= value < 100000:
            raise ValueError(f"{key} must be between 0 and 100000")
        out[key] = round(value, 1)
    if out["status"] == "Consumed" and (out["kcal"] is None or out["protein_g"] is None):
        raise ValueError(f"{food}: calories and protein are required for consumed food")
    out["notes"] = str(item.get("notes") or "").strip()[:400]
    return out


def app_note(item):
    """Notes-column text for a row the app adds, so the sheet shows where the values came from."""
    source = item.get("source") if item.get("source") in SOURCE_NOTES else "manual"
    what = SOURCE_NOTES[source]
    factor = item.get("factor")
    if source == "usual" and factor not in (None, 1, 1.0):
        what = f"your usual × {factor:g}"
    detail = str(item.get("notes") or "").strip()
    return (f"{APP_TAG} ({what})." + (f" {detail}" if detail and source != "usual" else ""))[:450]


def edit_note(existing):
    existing = (existing or "").strip()
    return existing if EDIT_TAG in existing else (existing + (" · " if existing else "") + EDIT_TAG)[:500]


def _range(layout, row, rows=1):
    cols = layout["indexes"].values()
    return {"sheetId": layout["sheet_id"], "startRowIndex": row, "endRowIndex": row + rows,
            "startColumnIndex": layout["start_col"] + min(cols), "endColumnIndex": layout["start_col"] + max(cols) + 1}


def _separator(layout, row, rgb):
    color = {"red": rgb[0] / 255, "green": rgb[1] / 255, "blue": rgb[2] / 255}
    return {"repeatCell": {"range": _range(layout, row), "cell": {"userEnteredFormat": {"backgroundColor": color}},
                           "fields": "userEnteredFormat.backgroundColor"}}


def build_requests(layout, day, items, separator_rgb, *, close_previous=False, close_after=False):
    """Requests for one batchUpdate: optional separator, food rows, optional separator."""
    day = date.fromisoformat(day)
    rgb = tuple(separator_rgb)
    row = layout["next_row"]
    plan = []
    if close_previous and not layout["last_is_separator"] and layout["last_food_day"]:
        plan.append(("separator", row))
        row += 1
    for item in items:
        plan.append(("item", row, item))
        row += 1
    if close_after:
        plan.append(("separator", row))
        row += 1
    requests = []
    if row > layout["row_count"]:
        requests.append({"appendDimension": {"sheetId": layout["sheet_id"], "dimension": "ROWS",
                                             "length": row - layout["row_count"] + 20}})
    cols = layout["indexes"]
    first_col = min(cols.values())
    for step in plan:
        if step[0] == "separator":
            requests.append(_separator(layout, step[1], rgb))
            continue
        _, target, item = step
        if layout["last_food_row"] is not None:
            # Match fonts, borders and the date format of the user's own rows.
            requests.append({"copyPaste": {"source": _range(layout, layout["last_food_row"]),
                                           "destination": _range(layout, target), "pasteType": "PASTE_FORMAT"}})
        values = {"date": {"numberValue": (day - EPOCH).days}}
        for key in TEXT_FIELDS:
            if key in cols and key != "date" and item.get(key):
                values[key] = {"stringValue": item[key]}
        for key in NUMBER_FIELDS:
            if key in cols and item.get(key) is not None:
                values[key] = {"numberValue": item[key]}
        cells = [{} for _ in range(max(cols.values()) - first_col + 1)]
        for key, value in values.items():
            cells[cols[key] - first_col] = {"userEnteredValue": value}
        if layout["last_food_row"] is None:
            cells[cols["date"] - first_col]["userEnteredFormat"] = {"numberFormat": {"type": "DATE", "pattern": "yyyy-mm-dd"}}
        requests.append({"updateCells": {"range": _range(layout, target), "rows": [{"values": cells}],
                                         "fields": "userEnteredValue" + ("" if layout["last_food_row"] is not None else ",userEnteredFormat.numberFormat")}})
    return requests, [step[1] + 1 for step in plan if step[0] == "item"]


def find_entry(layout, row, day, food):
    """The entry at a sheet row, but only if it is still the one the phone showed."""
    entry = next((e for e in layout["entries"] if e["row"] == int(row)), None)
    if entry is None or entry["date"] != day or entry["food"] != food:
        raise ValueError("That row changed in the sheet since you opened it. Tap ↻ at the top to refresh, then try again.")
    return entry


def edit_requests(layout, entry, item):
    """Overwrite one row's logged values in place. The date cell and unmapped columns are left alone."""
    item = {**item, "notes": edit_note(entry.get("notes"))}
    cols = layout["indexes"]
    requests = []
    for key in TEXT_FIELDS + NUMBER_FIELDS:
        if key not in cols or key not in item:
            continue
        value = item[key]
        cell = {} if value in (None, "") else {"userEnteredValue": {("numberValue" if key in NUMBER_FIELDS else "stringValue"): value}}
        column = layout["start_col"] + cols[key]
        requests.append({"updateCells": {"range": {"sheetId": layout["sheet_id"], "startRowIndex": entry["row"] - 1, "endRowIndex": entry["row"],
                                                   "startColumnIndex": column, "endColumnIndex": column + 1},
                                         "rows": [{"values": [cell]}], "fields": "userEnteredValue"}})
    return requests


def delete_requests(layout, entry):
    """Remove one food row from its day: later rows of that day move up one; the gap goes to the day's end.

    Only the logged columns move, so summary blocks and other days stay exactly where they are.
    """
    day_rows = [e["row"] for e in layout["entries"] if e["date"] == entry["date"]]
    last = max(day_rows)
    target = entry["row"] - 1
    requests = []
    if entry["row"] < last:
        source = _range(layout, entry["row"], last - entry["row"])
        requests.append({"cutPaste": {"source": source, "pasteType": "PASTE_NORMAL",
                                      "destination": {"sheetId": layout["sheet_id"], "rowIndex": target,
                                                      "columnIndex": source["startColumnIndex"]}}})
    else:
        requests.append({"updateCells": {"range": _range(layout, target), "fields": "userEnteredValue"}})
    return requests


# ---------- per-day summary blocks (columns L:P) ----------
# Each day has a small block beside its rows with SUMIFS formulas for that day. Older blocks
# stop counting at a fixed row (e.g. $E$4:$E$2036), so a row added later would be missed.
# Whenever the app writes to a day it opens those ranges ($E$4:$E) and, for a new day,
# copies the newest block so every day keeps its summary.
CLOSED_RANGE = re.compile(r"\$([A-Z]{1,3})\$(\d+):\$\1\$\d+")
RELATIVE_REF = re.compile(r"(?<![$A-Za-z0-9_])([A-Z]{1,3})(\d+)(?![\d(])")
DATE_CALL = re.compile(r"DATE\((\d{4}),\s*(\d{1,2}),\s*(\d{1,2})\)")


def _col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _outside_quotes(formula, fn):
    parts = formula.split('"')
    return '"'.join(fn(p) if i % 2 == 0 else p for i, p in enumerate(parts))


def open_ranges(formula):
    return _outside_quotes(formula, lambda p: CLOSED_RANGE.sub(r"$\1$\2:$\1", p))


def _date_token(day):
    d = date.fromisoformat(day)
    return f"DATE({d.year},{d.month},{d.day})"


def _cell_value(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return {"numberValue": value}
    value = str(value)
    return {"formulaValue": value} if value.startswith("=") else {"stringValue": value}


def summary_requests(token, config, layout, day, day_first_row, columns="L:P"):
    """Requests that keep `day`'s summary block correct. Returns (requests, note)."""
    tab = config["sheets"]["nutrition_range"].split("!")[0]
    first_letter, last_letter = columns.split(":")
    first_col, width = _col_index(first_letter), _col_index(last_letter) - _col_index(first_letter) + 1
    end_row = max(layout["next_row"], day_first_row) + 20
    values = sheet_values(token, config["sheets"]["spreadsheet_id"], f"{tab}!{first_letter}4:{last_letter}{end_row}", "SERIAL_NUMBER", "FORMULA")
    grid = {4 + i: (list(r) + [""] * width)[:width] for i, r in enumerate(values)}
    token_text = _date_token(day)

    def cell(row, col, value):
        return {"updateCells": {"range": {"sheetId": layout["sheet_id"], "startRowIndex": row - 1, "endRowIndex": row,
                                          "startColumnIndex": first_col + col, "endColumnIndex": first_col + col + 1},
                                "rows": [{"values": [{"userEnteredValue": _cell_value(value)}]}], "fields": "userEnteredValue"}}

    mine = [(r, c, v) for r, row in grid.items() for c, v in enumerate(row) if isinstance(v, str) and token_text in v]
    if mine:
        fixes = [cell(r, c, open_ranges(v)) for r, c, v in mine if open_ranges(v) != v]
        return fixes, None

    # No block for this day yet: copy the newest one.
    dated = {}
    for r, row in grid.items():
        for v in row:
            if isinstance(v, str) and (m := DATE_CALL.search(v)) and "IFS(" in v.upper():
                key = date(*map(int, m.groups())).isoformat()
                if key < day:
                    dated.setdefault(key, []).append(r)
    if not dated:
        return [], "No earlier summary block to copy"
    template_day = max(dated)
    rows = dated[template_day]
    top = max((r for r in range(min(rows), min(rows) - 6, -1)
               if r in grid and isinstance(grid[r][0], str) and grid[r][0].strip().endswith("Summary")), default=min(rows))
    bottom = max(rows)
    height = bottom - top + 1
    dest = day_first_row
    if any(str(v).strip() for r in range(dest, dest + height) for v in grid.get(r, [])):
        return [], "Summary block not added: cells L:P beside this day are already in use"
    offset = dest - top
    old_token = _date_token(template_day)
    title = date.fromisoformat(day).strftime("%B ") + str(date.fromisoformat(day).day) + date.fromisoformat(day).strftime(", %Y Summary")

    def shift(part):
        part = part.replace(old_token, token_text)
        part = CLOSED_RANGE.sub(r"$\1$\2:$\1", part)
        return RELATIVE_REF.sub(lambda m: f"{m.group(1)}{int(m.group(2)) + offset}", part)

    requests = [{"copyPaste": {"source": {"sheetId": layout["sheet_id"], "startRowIndex": top - 1, "endRowIndex": bottom,
                                          "startColumnIndex": first_col, "endColumnIndex": first_col + width},
                               "destination": {"sheetId": layout["sheet_id"], "startRowIndex": dest - 1, "endRowIndex": dest - 1 + height,
                                               "startColumnIndex": first_col, "endColumnIndex": first_col + width},
                               "pasteType": "PASTE_FORMAT"}}]
    for r in range(top, bottom + 1):
        for c, v in enumerate(grid.get(r, [""] * width)):
            if v == "" or v is None:
                continue
            if r == top and c == 0 and isinstance(v, str) and v.strip().endswith("Summary"):
                v = title
            elif isinstance(v, str) and v.startswith("="):
                v = _outside_quotes(v, shift)
            requests.append(cell(r + offset, c, v))
    return requests, None


def load(token, config):
    cfg = config["sheets"]
    grid = sheet_grid(token, cfg["spreadsheet_id"], cfg["nutrition_range"])
    return read_layout(grid, cfg["nutrition_columns"], cfg.get("separator_color_rgb", [74, 134, 232]))


def apply(token, config, requests):
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{quote(config['sheets']['spreadsheet_id'], safe='')}:batchUpdate"
    # Not retried: a repeated batch could add duplicate rows.
    return request_json(url, token=token, body={"requests": requests}, retry=False)
