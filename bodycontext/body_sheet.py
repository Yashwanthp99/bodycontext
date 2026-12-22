"""Weight and waist entries in a 'Body' tab of the same spreadsheet.

One row per date: date | weight_kg | waist_cm | body_fat_pct. Logging the same
date again updates that row instead of adding a duplicate. Values are stored in kg/cm/%.
Tabs created before body fat existed get the 4th header added automatically.
"""
from datetime import date
from urllib.parse import quote, urlencode

from .connectors import iso_dates, request_json, sheet_values

API = "https://sheets.googleapis.com/v4/spreadsheets/"
LIMITS = {"weight_kg": (25, 300), "waist_cm": (40, 200), "body_fat_pct": (3, 60)}
FIELDS = ("weight_kg", "waist_cm", "body_fat_pct")


def _tab_and_range(config):
    selected = config["sheets"].get("body_range") or "'Body'!A:D"
    tab = selected.split("!")[0].strip("'")
    return tab, selected


def _header(config):
    cols = config["sheets"].get("body_columns") or {}
    return [cols.get(k, k) for k in ("date",) + FIELDS]


def ensure_tab(token, config):
    """Create the Body tab with its header row if the spreadsheet doesn't have one."""
    sid = quote(config["sheets"]["spreadsheet_id"], safe="")
    tab, _ = _tab_and_range(config)
    meta = request_json(API + sid + "?" + urlencode({"fields": "sheets.properties.title"}), token=token)
    if tab in [s["properties"]["title"] for s in meta.get("sheets", [])]:
        header = (sheet_values(token, config["sheets"]["spreadsheet_id"], f"'{tab}'!A1:D1") or [[]])[0]
        if [str(v).strip() for v in header[:3]] == _header(config)[:3] and len(header) < 4:
            _put(token, config, f"'{tab}'!D1", [[_header(config)[3]]])  # add the body fat column
        return False
    request_json(API + sid + ":batchUpdate", token=token, retry=False,
                 body={"requests": [{"addSheet": {"properties": {"title": tab, "gridProperties": {"frozenRowCount": 1}}}}]})
    _put(token, config, f"'{tab}'!A1:D1", [_header(config)])
    return True


def _put(token, config, a1, rows):
    """values.update (PUT) with RAW input so dates stay plain YYYY-MM-DD text."""
    sid = quote(config["sheets"]["spreadsheet_id"], safe="")
    url = API + sid + "/values/" + quote(a1, safe="") + "?valueInputOption=RAW"
    return request_json(url, token=token, method="PUT", retry=False,
                        body={"range": a1, "majorDimension": "ROWS", "values": rows})


def read(token, config):
    _, selected = _tab_and_range(config)
    values = iso_dates(sheet_values(token, config["sheets"]["spreadsheet_id"], selected, "SERIAL_NUMBER"), _header(config)[0])
    if not values:
        return [], []
    header = [str(v).strip() for v in values[0]]
    if header[:3] != _header(config)[:3]:
        raise ValueError(f"The Body tab's first row must be: {', '.join(_header(config))}")
    entries = []
    for number, row in enumerate(values[1:], 2):
        row = list(row) + [""] * (4 - len(row))
        if not str(row[0]).strip():
            continue
        entries.append({"row": number, "date": str(row[0]).strip(),
                        **{k: row[i] if isinstance(row[i], (int, float)) else None for i, k in enumerate(FIELDS, 1)}})
    return header, entries


def clean(day, weight_kg, waist_cm, today, body_fat_pct=None):
    day = date.fromisoformat(str(day)).isoformat()
    if day > today:
        raise ValueError("Can't log a future date")
    out = {"date": day}
    for key, value in (("weight_kg", weight_kg), ("waist_cm", waist_cm), ("body_fat_pct", body_fat_pct)):
        if value in (None, ""):
            out[key] = None
            continue
        value = float(value)
        low, high = LIMITS[key]
        if not low <= value <= high:
            raise ValueError(f"{key.replace('_', ' ')} looks wrong: expected {low}–{high}")
        out[key] = round(value, 2)
    if all(out[k] is None for k in FIELDS):
        raise ValueError("Enter a weight, waist or body fat value")
    return out


def save(token, config, entry):
    """Update that date's row if it exists (only the fields given), else append a row."""
    tab, _ = _tab_and_range(config)
    _, entries = read(token, config)
    existing = next((e for e in entries if e["date"] == entry["date"]), None)
    if existing:
        merged = [entry["date"]] + [entry.get(k) if entry.get(k) is not None else existing.get(k) for k in FIELDS]
        row = existing["row"]
    else:
        merged = [entry["date"]] + [entry.get(k) for k in FIELDS]
        row = max([e["row"] for e in entries], default=1) + 1
    a1 = f"'{tab}'!A{row}:D{row}"
    _put(token, config, a1, [["" if v is None else v for v in merged]])
    return {"row": row, "updated": bool(existing), "date": merged[0], **dict(zip(FIELDS, merged[1:]))}
