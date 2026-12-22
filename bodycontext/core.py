from __future__ import annotations

import csv
import json
import math
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean


def number(value, name, *, optional=False):
    if value is None or str(value).strip() == "":
        if optional:
            return None
        raise ValueError(f"Missing {name}")
    if isinstance(value, bool):
        raise ValueError(f"{name} must be numeric")
    result = float(str(value).replace(",", ""))
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"Invalid {name}; expected a finite, nonnegative number")
    return result


def parse_table(values, columns, kind):
    """One row per date. Never combine meal rows with daily summary rows."""
    if not values:
        raise ValueError("Empty sheet range; check the configured tab and range")
    header = [str(v).strip() for v in values[0]]
    required = ("date", "kcal", "protein_g", "complete") if kind == "nutrition" else ("date", "weight_kg", "waist_cm")
    if len(header) != len(set(header)):
        raise ValueError("Duplicate column headers in selected range")
    for key in required:
        if key not in columns or columns[key] not in header:
            raise ValueError(f"Missing mapped column: {key}")
    output = []
    seen = set()
    for row_number, row in enumerate(values[1:], 2):
        if not any(str(v).strip() for v in row):
            continue
        mapped = {key: row[header.index(label)] if label in header and header.index(label) < len(row) else ""
                  for key, label in columns.items()}
        raw_date = str(mapped.get("date", "")).strip()
        try:
            day = date.fromisoformat(raw_date).isoformat()
        except ValueError as exc:
            raise ValueError(f"Row {row_number}: use ISO date YYYY-MM-DD, not totals or a date serial") from exc
        if day in seen:
            raise ValueError(f"Duplicate daily date {day}; select one daily summary table")
        seen.add(day)
        result = {"date": day}
        if kind == "nutrition":
            completion = str(mapped.get("complete", "")).strip().lower()
            if completion not in ("true", "false", "1", "0", "yes", "no", ""):
                raise ValueError(f"Row {row_number}: complete must be TRUE/FALSE")
            result["complete"] = completion in ("true", "1", "yes")
            for key in ("kcal", "protein_g", "carbs_g", "fat_g"):
                result[key] = number(mapped.get(key), key, optional=True)
            if result["complete"] and any(result[k] is None for k in ("kcal", "protein_g")):
                raise ValueError(f"Row {row_number}: a complete day needs calories and protein")
        else:
            for key in ("weight_kg", "waist_cm", "body_fat_pct"):
                result[key] = number(mapped.get(key), key, optional=True)
                if result[key] is not None and result[key] <= 0:
                    raise ValueError(f"Row {row_number}: {key} must be positive or blank")
        output.append(result)
    if not output:
        raise ValueError("Range has no dated records; existing data was kept")
    return output


def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.reader(handle))


class Store:
    def __init__(self, path, mode):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT)")
        prior = self.db.execute("SELECT value FROM metadata WHERE key='mode'").fetchone()
        if prior and prior[0] != mode:
            self.db.close()
            raise ValueError("Demo and live data must use separate databases")
        self.mode = mode
        self.db.execute("INSERT OR IGNORE INTO metadata VALUES ('mode', ?)", (mode,))
        self.db.execute("""CREATE TABLE IF NOT EXISTS observations (
            dataset TEXT, day TEXT, payload TEXT, fetched_at TEXT, source TEXT,
            PRIMARY KEY(dataset, day))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS syncs (
            dataset TEXT PRIMARY KEY, fetched_at TEXT, source TEXT)""")
        self.db.commit()

    def close(self):
        self.db.close()

    def meta(self, key):
        row = self.db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES (?, ?)", (key, value))

    def first_day(self, dataset):
        return self.db.execute("SELECT MIN(day) FROM observations WHERE dataset=?", (dataset,)).fetchone()[0]

    def replace(self, dataset, rows, source, start=None, end=None):
        """Atomic replacement prevents duplicates and handles edits/deletions."""
        if (start is None) != (end is None):
            raise ValueError("Both range bounds required")
        dates = [row["date"] for row in rows]
        if len(dates) != len(set(dates)):
            raise ValueError("Duplicate snapshot date")
        if start and any(not start <= day < end for day in dates):
            raise ValueError("Snapshot outside its requested window")
        fetched = datetime.now(timezone.utc).isoformat()
        with self.db:
            if start:
                self.db.execute("DELETE FROM observations WHERE dataset=? AND day>=? AND day<?", (dataset, start, end))
            else:
                self.db.execute("DELETE FROM observations WHERE dataset=?", (dataset,))
            self.db.executemany("INSERT INTO observations VALUES (?,?,?,?,?)", [
                (dataset, row["date"], json.dumps(row, allow_nan=False), fetched, source) for row in rows
            ])
            self.db.execute("INSERT OR REPLACE INTO syncs VALUES (?,?,?)", (dataset, fetched, source))

    def rows(self, dataset, start, end):
        return {day: json.loads(payload) for day, payload in self.db.execute(
            "SELECT day,payload FROM observations WHERE dataset=? AND day>=? AND day<? ORDER BY day",
            (dataset, start, end))}

    def status(self):
        return [{"dataset": ds, "fetched_at": ts, "source": src} for ds, ts, src in self.db.execute(
            "SELECT dataset,fetched_at,source FROM syncs ORDER BY dataset")]


def body_composition(body, wearable, pair_days=3):
    """Per-date weight, body fat %, fat mass and lean mass. Your own entries win over Fitbit's.

    body / wearable: {date: row}. A body-fat reading without a same-day weight borrows the
    closest weight within `pair_days`, so a gym scan still gives lean mass.
    """
    days = sorted(set(body) | set(wearable))
    merged = []
    for day in days:
        b, w = body.get(day, {}), wearable.get(day, {})
        weight = b.get("weight_kg") if b.get("weight_kg") is not None else w.get("fitbit_weight_kg")
        fat = b.get("body_fat_pct") if b.get("body_fat_pct") is not None else w.get("fitbit_body_fat_pct")
        if weight is None and fat is None:
            continue
        own = (b.get("weight_kg") is not None or weight is None) and (b.get("body_fat_pct") is not None or fat is None)
        merged.append({"date": day, "weight_kg": weight, "body_fat_pct": fat, "source": "you" if own else "fitbit"})
    weighed = [(date.fromisoformat(m["date"]), m["weight_kg"]) for m in merged if m["weight_kg"] is not None]
    for m in merged:
        weight = m["weight_kg"]
        if m["body_fat_pct"] is not None and weight is None and weighed:
            day = date.fromisoformat(m["date"])
            gap, near = min((abs((d - day).days), v) for d, v in weighed)
            weight = near if gap <= pair_days else None
        if m["body_fat_pct"] is not None and weight is not None:
            m["fat_mass_kg"] = round(weight * m["body_fat_pct"] / 100, 2)
            m["lean_mass_kg"] = round(weight - m["fat_mass_kg"], 2)
        else:
            m["fat_mass_kg"] = m["lean_mass_kg"] = None
    return merged


def avg(values):
    values = [v for v in values if v is not None]
    return round(mean(values), 2) if values else None


def report(store, end, days=14, goal=None):
    """end is exclusive. For live reports default to today's local date."""
    end_date = date.fromisoformat(end)
    if not 1 <= days <= 1100:
        raise ValueError("Choose 1–1100 days")
    start_date = end_date - timedelta(days=days)
    start = start_date.isoformat()
    nutrition = store.rows("nutrition", start, end)
    wearable = store.rows("wearable", start, end)
    body = store.rows("body", start, end)
    daily = []
    for offset in range(days):
        day = (start_date + timedelta(days=offset)).isoformat()
        n, w, b = nutrition.get(day, {}), wearable.get(day, {}), body.get(day, {})
        complete = n.get("complete", False)
        intake, burn = n.get("kcal"), w.get("total_burn_kcal")
        daily.append({
            "date": day, "intake_kcal": intake, "protein_g": n.get("protein_g"),
            "carbs_g": n.get("carbs_g"), "fat_g": n.get("fat_g"), "fiber_g": n.get("fiber_g"),
            "sugar_g": n.get("sugar_g"), "sodium_mg": n.get("sodium_mg"),
            "food_log_complete": complete, "food_log_completion_basis": n.get("completion_basis", "explicit_complete_flag" if complete else "unconfirmed"),
            "total_burn_kcal_estimate": burn,
            "estimated_balance_kcal": round(intake-burn, 1) if complete and intake is not None and burn is not None else None,
            "steps": w.get("steps"), "longest_sleep_hours": w.get("longest_sleep_hours"),
            "weight_kg": b.get("weight_kg"), "waist_cm": b.get("waist_cm"),
            "evidence": [f"{dataset}:{day}" for dataset, rows in (("nutrition", nutrition), ("wearable", wearable), ("body", body)) if day in rows]
        })
    complete_days = [r for r in daily if r["food_log_complete"]]
    matched = [r for r in daily if r["estimated_balance_kcal"] is not None]
    goal = goal or {}
    target = goal.get("protein_g_per_day")
    if target is not None:
        target = number(target, "protein goal")
        if target <= 0:
            raise ValueError("Protein goal must be positive or null")
    # A range like 130–140 g: reaching the lower end counts as a day met.
    target_min = number(goal["protein_g_min"], "protein minimum") if goal.get("protein_g_min") is not None else target
    kcal_min = goal.get("kcal_min")
    kcal_max = goal.get("kcal_max")
    kcal_min = number(kcal_min, "kcal_min") if kcal_min is not None else None
    kcal_max = number(kcal_max, "kcal_max") if kcal_max is not None else None
    if kcal_min is not None and kcal_max is not None and kcal_min > kcal_max:
        raise ValueError("Goal kcal_min must not exceed kcal_max")
    def window_summary(rows):
        weights = [r["weight_kg"] for r in rows if r["weight_kg"] is not None]
        return {"weight_days": len(weights), "mean_weight_kg": avg(weights)}
    recent = window_summary(daily[-7:])
    previous = window_summary(daily[-14:-7]) if days >= 14 else {"weight_days": 0, "mean_weight_kg": None}
    # This is a product coverage rule, not a clinical threshold.
    delta = round(recent["mean_weight_kg"] - previous["mean_weight_kg"], 3) if min(recent["weight_days"], previous["weight_days"]) >= 3 else None
    mean_protein, mean_weight = avg(r["protein_g"] for r in complete_days), avg(r["weight_kg"] for r in daily)
    protein_per_kg = round(mean_protein / mean_weight, 2) if mean_protein is not None and mean_weight else None
    waist = [(r["date"], r["waist_cm"]) for r in daily if r["waist_cm"] is not None]
    coverage = {"requested_days": days, "complete_food_days": len(complete_days), "paired_energy_days": len(matched),
                "wearable_days": sum(r["total_burn_kcal_estimate"] is not None for r in daily),
                "weight_days": sum(r["weight_kg"] is not None for r in daily)}
    warnings = ["Wearable burn and food calories are estimates; energy balance is not measured fat change.",
                "Total burn already includes exercise; never add workout calories again.",
                "Sleep is the longest recorded session ending on each date, not total sleep including all naps."]
    if len(complete_days) < days:
        warnings.append("Incomplete or missing food days are excluded from intake and energy-balance averages.")
    if any(r["food_log_completion_basis"] == "inferred_from_blue_separator" for r in daily):
        warnings.append("Daily Log completion is inferred from a blue separator after the day's entries. This marks a closed block, not proof that every meal was logged.")
    if len(matched) < 7:
        warnings.append("Fewer than 7 paired days: do not suggest a calorie-target adjustment from this window.")
    if delta is None:
        warnings.append("Weight trend needs at least 3 measurements in each of the two latest 7-day windows.")
    if store.mode == "demo":
        warnings.insert(0, "SYNTHETIC DEMO: none of these measurements belong to the user.")
    sync_status = store.status()
    for item in sync_status:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(item["fetched_at"])).total_seconds() / 3600
        if age > 36:
            warnings.append(f"{item['dataset']} last fetched over 36 hours ago; it may be stale.")
    return {
        "mode": store.mode, "window": {"start_inclusive": start, "end_exclusive": end},
        "goal": goal, "coverage": coverage,
        "summary": {
            "mean_intake_kcal_on_complete_days": avg(r["intake_kcal"] for r in complete_days),
            "mean_protein_g_on_complete_days": avg(r["protein_g"] for r in complete_days),
            "mean_intake_kcal_on_paired_days": avg(r["intake_kcal"] for r in matched),
            "mean_total_burn_kcal_on_paired_days": avg(r["total_burn_kcal_estimate"] for r in matched),
            "mean_estimated_balance_kcal_on_paired_days": avg(r["estimated_balance_kcal"] for r in matched),
            "mean_longest_sleep_hours": avg(r["longest_sleep_hours"] for r in daily),
            "mean_carbs_g_on_complete_days": avg(r["carbs_g"] for r in complete_days),
            "mean_fat_g_on_complete_days": avg(r["fat_g"] for r in complete_days),
            "mean_fiber_g_on_complete_days": avg(r["fiber_g"] for r in complete_days),
            "mean_protein_g_per_kg_on_complete_days": protein_per_kg,
            "kcal_target_min": kcal_min, "kcal_target_max": kcal_max,
            "kcal_target_days_in_range": sum((kcal_min is None or r["intake_kcal"] >= kcal_min) and (kcal_max is None or r["intake_kcal"] <= kcal_max)
                                             for r in complete_days if r["intake_kcal"] is not None) if (kcal_min, kcal_max) != (None, None) else None,
            "protein_target_g": target,
            "protein_target_min_g": target_min,
            "protein_target_days_met": sum(r["protein_g"] >= target_min for r in complete_days) if target_min is not None else None,
            "steps_target": goal.get("steps_per_day") or 10000,
            "latest_week": recent, "previous_week": previous, "weekly_mean_weight_change_kg": delta,
            "waist_first": waist[0] if waist else None, "waist_last": waist[-1] if waist else None,
        }, "warnings": warnings, "source_status": sync_status, "daily": daily,
    }
