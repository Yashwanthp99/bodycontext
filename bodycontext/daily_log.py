"""Aggregate meal rows by date; infer closed days from blank blue separators."""
from datetime import date, timedelta

from .core import number

MACROS = ("kcal", "protein_g", "carbs_g", "fat_g")
# Summed only when the sheet has a mapped column for them; never required.
OPTIONAL_NUTRIENTS = ("fiber_g", "sugar_g", "sodium_mg")


def cell_value(cell):
    value = cell.get("effectiveValue", {})
    if "errorValue" in value:
        raise ValueError("A Daily Log cell contains a spreadsheet formula error")
    for key in ("numberValue", "stringValue", "boolValue"):
        if key in value:
            return value[key]
    return cell.get("formattedValue", "")


def cell_date(cell):
    raw = cell_value(cell)
    if raw == "":
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        raw = number(raw, "date serial")
        return (date(1899, 12, 30) + timedelta(days=int(raw))).isoformat()
    return date.fromisoformat(str(raw).strip()).isoformat()


def is_separator(cells, indexes, rgb):
    """A date-only/blank row with the configured fill across key columns."""
    def at(key):
        index = indexes[key]
        return cells[index] if index < len(cells) else {}
    # Never treat a blue food row or subtotal as a separator.
    if cell_value(at("food")) != "" or any(cell_value(at(k)) != "" for k in MACROS):
        return False
    for key in ("date", "food", "kcal", "protein_g", "status"):
        fmt = at(key).get("effectiveFormat", {})
        color = fmt.get("backgroundColorStyle", {}).get("rgbColor", fmt.get("backgroundColor", {}))
        if not color or any(abs(color.get(channel, 0)*255 - target) > 3 for channel, target in zip(("red", "green", "blue"), rgb)):
            return False
    return True


def parse_daily_log(grid, columns, today, separator_color_rgb=(74, 134, 232)):
    """Read one range whose first row is the header. Returned complete is inferred.

    Every dated food row contributes to its own day, including a correction
    entered later in the sheet. A separator must follow the last such row.
    Food rows with missing dates are accepted only inside an active dated block.
    """
    today = date.fromisoformat(today).isoformat()
    blocks = [block for sheet in grid.get("sheets", []) for block in sheet.get("data", [])]
    if len(blocks) != 1 or not blocks[0].get("rowData"):
        raise ValueError("Daily Log needs one nonempty range beginning at its header row")
    block = blocks[0]
    rows = block["rowData"]
    header = [str(cell_value(c)).strip() for c in rows[0].get("values", [])]
    required = ("date", "food", "status", *MACROS)
    indexes = {}
    for key in required:
        label = columns.get(key)
        if not label or header.count(label) != 1:
            raise ValueError(f"Missing or duplicate Daily Log header: {key}")
        indexes[key] = header.index(label)
    extras = tuple(k for k in OPTIONAL_NUTRIENTS if columns.get(k) and header.count(columns[k]) == 1)
    for key in extras:
        indexes[key] = header.index(columns[key])
    rgb = tuple(separator_color_rgb)
    if len(rgb) != 3 or any(not isinstance(v, int) or not 0 <= v <= 255 for v in rgb):
        raise ValueError("separator_color_rgb must contain three integers from 0 to 255")
    days = {}
    active_day = None
    last_food_day = None
    for offset, row in enumerate(rows[1:], 1):
        row_number = block.get("startRow", 0) + offset + 1
        cells = row.get("values", [])
        def at(key):
            index = indexes[key]
            return cells[index] if index < len(cells) else {}
        # Repeated table headers are decoration, not a completed-day marker.
        if str(cell_value(at("date"))).strip() == columns["date"] and str(cell_value(at("food"))).strip() == columns["food"]:
            continue
        if is_separator(cells, indexes, rgb):
            marker_day = cell_date(at("date"))
            if last_food_day is not None:
                # A dated separator may label the preceding or upcoming block.
                days[last_food_day]["closed"] = True
            active_day = marker_day
            continue
        if not any(cell_value(c) != "" for c in cells):
            continue
        day = cell_date(at("date")) or active_day
        food = str(cell_value(at("food"))).strip()
        if not food:
            if any(cell_value(at(k)) != "" for k in MACROS):
                raise ValueError(f"Daily Log row {row_number}: nutrition values without a food item; exclude totals")
            if day:
                active_day = day
            continue
        if day is None:
            raise ValueError(f"Daily Log row {row_number}: food item has no unambiguous date")
        active_day = last_food_day = day
        record = days.setdefault(day, {"date": day, "closed": False, "item_count": 0, "row_numbers": [],
                                      "missing": set(), **{k: 0.0 for k in MACROS + extras}})
        # Later entries reopen a day until another separator closes the block.
        record["closed"] = False
        status = str(cell_value(at("status"))).strip().casefold()
        if status in ("skipped", "planned", "pending", "not consumed"):
            continue
        if status != "consumed":
            raise ValueError(f"Daily Log row {row_number}: unrecognized Status; expected Consumed or Skipped/Planned/Pending")
        record["item_count"] += 1
        record["row_numbers"].append(row_number)
        for key in MACROS + extras:
            value = number(cell_value(at(key)), f"{key} in row {row_number}", optional=True)
            if value is None:
                record["missing"].add(key)
            else:
                record[key] += value
    output = []
    for day, record in sorted(days.items()):
        if record["item_count"] == 0:
            continue
        missing_required = bool(record["missing"] & {"kcal", "protein_g"})
        complete = day < today and record["closed"] and not missing_required
        if day >= today:
            basis = "open_current_or_future_day"
        elif missing_required:
            basis = "missing_nutrition_values"
        elif not record["closed"]:
            basis = "no_closing_separator"
        else:
            basis = "inferred_from_blue_separator"
        output.append({"date": day, "complete": complete, "completion_basis": basis,
                       "consumed_items": record["item_count"], "source_rows": record["row_numbers"],
                       **{k: None if k in record["missing"] else round(record[k], 4) for k in MACROS + extras}})
    if not output:
        raise ValueError("No consumed food entries found; prior nutrition snapshot was kept")
    return output
