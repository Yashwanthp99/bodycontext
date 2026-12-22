"""Everything one user stores, kept apart from every other user.

users/{uid}                 profile, settings, health connection, bookkeeping
users/{uid}/meals/{id}      one logged food item
users/{uid}/days/{date}     that day's totals (kept in step with meals) and the "finished" flag
users/{uid}/body/{date}     weight, waist, body fat you entered
users/{uid}/wearable/{date} Fitbit / Google Health daily values
users/{uid}/quota/{date}    AI uses that day
"""
import secrets
from datetime import date, datetime, timedelta, timezone

from .foods import DEFAULT_MEALS, NUMBER_FIELDS, day_totals

DEFAULT_GOAL = {"kcal_min": 2000, "kcal_max": 2200, "protein_g_min": 120, "protein_g_per_day": 140, "steps_per_day": 10000}
GOAL_LIMITS = {"kcal_min": (800, 6000), "kcal_max": (800, 6000), "protein_g_min": (20, 400),
               "protein_g_per_day": (20, 400), "steps_per_day": (1000, 50000)}
BODY_FIELDS = ("weight_kg", "waist_cm", "body_fat_pct")


def check_timezone(name):
    from zoneinfo import ZoneInfo
    name = str(name or "")
    try:
        if not name or len(name) > 64:
            raise ValueError
        ZoneInfo(name)
    except (ValueError, KeyError):  # ZoneInfoNotFoundError is a KeyError
        raise ValueError(f"Unknown timezone: {name[:64]}") from None
    return name


def now_iso():
    return datetime.now(timezone.utc).isoformat()


class UserData:
    def __init__(self, db, uid):
        if not uid or "/" in uid:
            raise ValueError("Bad user id")
        self.db, self.uid = db, uid
        self.root = ("users", uid)

    # ---------- profile & settings ----------
    def profile(self):
        return self.db.get(self.root)

    def create_or_touch(self, email, timezone_name=None):
        existing = self.profile()
        if existing is None:
            self.db.set(self.root, {"email": email, "created_at": now_iso(), "last_seen": now_iso(),
                                    "settings": {"goal": dict(DEFAULT_GOAL), "units": {"weight": "kg", "waist": "cm"},
                                                 "timezone": timezone_name or "UTC", "diet": ""}})
            return True
        self.db.set(self.root, {"email": email, "last_seen": now_iso()}, merge=True)
        return False

    def settings(self):
        return (self.profile() or {}).get("settings") or {"goal": dict(DEFAULT_GOAL), "units": {"weight": "kg", "waist": "cm"},
                                                        "timezone": "UTC", "diet": ""}

    def update_settings(self, changes):
        current = self.settings()
        if "goal" in changes:
            goal = dict(current.get("goal") or DEFAULT_GOAL)
            for key, value in (changes["goal"] or {}).items():
                if key not in GOAL_LIMITS:
                    raise ValueError(f"Unknown goal: {key}")
                lo, hi = GOAL_LIMITS[key]
                value = float(value)
                if not lo <= value <= hi:
                    raise ValueError(f"{key} must be between {lo} and {hi}")
                goal[key] = round(value)
            if goal["kcal_min"] > goal["kcal_max"]:
                raise ValueError("The lowest calorie target can't be above the highest")
            if goal["protein_g_min"] > goal["protein_g_per_day"]:
                raise ValueError("The lowest protein target can't be above the protein goal")
            current["goal"] = goal
        if "units" in changes:
            units = changes["units"] or {}
            if units.get("weight", "kg") not in ("kg", "lb") or units.get("waist", "cm") not in ("cm", "in"):
                raise ValueError("Units must be kg/lb and cm/in")
            current["units"] = {"weight": units.get("weight", "kg"), "waist": units.get("waist", "cm")}
        if "timezone" in changes:
            current["timezone"] = check_timezone(changes["timezone"])
        if "diet" in changes:
            current["diet"] = str(changes["diet"] or "").strip()[:120]
        self.db.set(self.root, {"settings": current}, merge=True)
        return current

    def set_fields(self, **fields):
        self.db.set(self.root, fields, merge=True)

    # ---------- meals ----------
    def meals(self, start, end):
        return [{"id": i, **d} for i, d in self.db.query(self.root + ("meals",), start, end)]

    def meal(self, meal_id):
        doc = self.db.get(self.root + ("meals", str(meal_id)))
        if doc is None:
            raise LookupError("That item no longer exists. Pull down to refresh.")
        return {"id": meal_id, **doc}

    def add_meals(self, day, items):
        stamp = now_iso()
        ids = []
        for n, item in enumerate(items):
            meal_id = secrets.token_urlsafe(12)
            self.db.set(self.root + ("meals", meal_id), {**item, "date": day, "created_at": f"{stamp}#{n:02d}", "updated_at": stamp})
            ids.append(meal_id)
        self._refresh_day(day)
        return ids

    def update_meal(self, meal_id, item, day=None):
        old = self.meal(meal_id)
        new_day = day or old["date"]
        self.db.set(self.root + ("meals", meal_id), {**item, "date": new_day, "created_at": old.get("created_at", now_iso()),
                                                     "updated_at": now_iso()})
        self._refresh_day(old["date"])
        if new_day != old["date"]:
            self._refresh_day(new_day)

    def delete_meal(self, meal_id):
        old = self.meal(meal_id)
        self.db.delete(self.root + ("meals", meal_id))
        self._refresh_day(old["date"])
        return old

    def _refresh_day(self, day):
        """Recompute one day's totals from its items (a day has at most a few dozen)."""
        entries = self.meals(day, (date.fromisoformat(day) + timedelta(days=1)).isoformat())
        path = self.root + ("days", day)
        prior = self.db.get(path) or {}
        if not entries:
            if prior.get("finished"):
                self.db.set(path, {"date": day, "count": 0, "finished": prior["finished"]})
            else:
                self.db.delete(path)
        else:
            self.db.set(path, {"date": day, "count": len(entries), "finished": bool(prior.get("finished")),
                               "updated_at": now_iso(), **day_totals(entries)})
        profile = self.profile() or {}
        first, last = profile.get("first_food_day"), profile.get("last_food_day")
        if entries:
            first, last = min(filter(None, (first, day))), max(filter(None, (last, day)))
        elif day in (first, last):  # the first or last logged day just became empty: look it up again
            days = [i for i, d in self.db.query(self.root + ("days",)) if d.get("count")]
            first, last = (days[0], days[-1]) if days else (None, None)
        self.db.set(self.root, {"first_food_day": first, "last_food_day": last, "usuals_dirty": True}, merge=True)

    def day(self, day):
        return self.db.get(self.root + ("days", day)) or {"date": day, "count": 0, "finished": False}

    def set_finished(self, day, finished):
        current = self.db.get(self.root + ("days", day))
        if current is None and finished:
            raise ValueError("Nothing is logged on that day yet")
        if current is not None:
            self.db.set(self.root + ("days", day), {"finished": bool(finished)}, merge=True)

    def meal_names(self, today):
        since = (date.fromisoformat(today) - timedelta(days=60)).isoformat()
        seen = []
        for m in self.meals(since, None):
            if m.get("meal") and m["meal"] not in seen:
                seen.append(m["meal"])
        return seen + [m for m in DEFAULT_MEALS if m not in seen]

    # ---------- body ----------
    def body(self, start=None, end=None):
        return {d["date"]: d for _, d in self.db.query(self.root + ("body",), start, end)}

    def save_body(self, entry):
        path = self.root + ("body", entry["date"])
        existing = self.db.get(path)
        merged = {"date": entry["date"], **{k: entry.get(k) if entry.get(k) is not None else (existing or {}).get(k) for k in BODY_FIELDS}}
        self.db.set(path, merged)
        return {**merged, "updated": existing is not None}

    def delete_body(self, day):
        self.db.delete(self.root + ("body", day))

    # ---------- wearable ----------
    def wearable(self, start=None, end=None):
        return {d["date"]: d for _, d in self.db.query(self.root + ("wearable",), start, end)}

    def replace_wearable(self, rows, start, end):
        for day in self.wearable(start, end):
            self.db.delete(self.root + ("wearable", day))
        for row in rows:
            if not start <= row["date"] < end:
                raise ValueError("Wearable row outside its window")
            self.db.set(self.root + ("wearable", row["date"]), row)

    # ---------- AI quota ----------
    def use_ai(self, today, limit):
        """Count one AI use for today. Returns uses left, or None when the limit is reached."""
        used = self.db.increment(self.root + ("quota", today), "ai", limit)
        return None if used is None else limit - used

    def ai_left(self, today, limit):
        return max(0, limit - ((self.db.get(self.root + ("quota", today)) or {}).get("ai", 0)))

    # ---------- account ----------
    def delete_everything(self):
        self.db.delete_tree(self.root)


class ReportStore:
    """Adapter so core.report() reads one user's data the way it read the old SQLite store."""
    mode = "live"

    def __init__(self, user, today):
        self.user, self.today = user, today

    def rows(self, dataset, start, end):
        if dataset == "wearable":
            return self.user.wearable(start, end)
        if dataset == "body":
            return {d: {k: v for k, v in row.items() if k in ("date",) + BODY_FIELDS} for d, row in self.user.body(start, end).items()}
        if dataset != "nutrition":
            return {}
        last = (self.user.profile() or {}).get("last_food_day")
        out = {}
        for _, d in self.user.db.query(self.user.root + ("days",), start, end):
            if not d.get("count"):
                continue
            # Finished in the app, or closed automatically because you logged a later day.
            auto = last is not None and d["date"] < last
            complete = bool(d.get("finished")) or auto
            out[d["date"]] = {"date": d["date"], **{k: d.get(k) for k in NUMBER_FIELDS}, "complete": complete,
                              "completion_basis": "finished_in_app" if d.get("finished") else
                              "auto_closed_next_day" if auto else "unconfirmed"}
        return out

    def first_day(self, dataset):
        return (self.user.profile() or {}).get("first_food_day") if dataset == "nutrition" else None

    def status(self):
        synced = (self.user.profile() or {}).get("wearable_synced_at")
        return [{"dataset": "wearable", "fetched_at": synced, "source": "google_health_v4"}] if synced else []
