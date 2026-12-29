"""BodyContext API for the Android app (multi-user).

Run locally (in-memory data, fake-free):  DB=memory SESSION_SECRET=... GOOGLE_CLIENT_IDS=... uvicorn bodycontext.web:app
Every /v1 route except sign-in needs "Authorization: Bearer <session token>".
"""
import csv
import io
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from . import auth, coach, health, meal_ai, usuals
from .coach import ask
from .connectors import APIError
from .core import body_composition, report
from .foods import NUMBER_FIELDS, clean_item, day_totals
from .userstore import BODY_FIELDS, ReportStore, UserData, check_timezone

PAGES = Path(__file__).resolve().parent / "pages"
AI_DAILY_LIMIT = int(os.getenv("AI_DAILY_LIMIT", "20"))
# Accounts with no daily AI limit (e.g. the developer), as comma-separated emails in the environment, never in code.
UNLIMITED_EMAILS = {e.strip().lower() for e in os.getenv("UNLIMITED_EMAILS", "").split(",") if e.strip()}
UNLIMITED = -1  # ai_left value meaning "no limit"


def unlimited(user):
    return bool(UNLIMITED_EMAILS) and ((user.profile() or {}).get("email") or "").lower() in UNLIMITED_EMAILS


def ai_left(user, today):
    return UNLIMITED if unlimited(user) else user.ai_left(today.isoformat(), AI_DAILY_LIMIT)
RANGES = {"7": 7, "14": 14, "28": 28, "3m": 91, "6m": 182, "9m": 273}
BODY_LIMITS = {"weight_kg": (25, 300), "waist_cm": (40, 200), "body_fat_pct": (3, 60)}


def make_db():
    if os.getenv("DB", "firestore") == "memory":
        from .db import MemoryDB
        return MemoryDB()
    from .db import FirestoreDB
    return FirestoreDB(os.getenv("FIRESTORE_PROJECT") or None, os.getenv("FIRESTORE_DATABASE", "(default)"))


DB = make_db()
app = FastAPI(title="BodyContext API", docs_url=None, redoc_url=None, openapi_url=None)


# ---------- errors ----------

@app.exception_handler(ValueError)
async def bad_input(_, exc):
    return JSONResponse({"error": str(exc)}, status_code=400)


@app.exception_handler(PermissionError)
async def not_signed_in(_, exc):
    return JSONResponse({"error": str(exc), "signin": True}, status_code=401)


@app.exception_handler(LookupError)
async def missing(_, exc):
    return JSONResponse({"error": str(exc).strip("'\"")}, status_code=404)


class QuotaExceeded(Exception):
    pass


@app.exception_handler(QuotaExceeded)
async def quota(_, exc):
    return JSONResponse({"error": str(exc), "quota": True}, status_code=429)


@app.exception_handler(APIError)
async def upstream(_, exc):
    message = str(exc)
    reconnect = "reconnect" in message.lower() or "connect fitbit" in message.lower()
    return JSONResponse({"error": message, "reconnect_health": reconnect}, status_code=409 if reconnect else 502)


# ---------- helpers ----------

def current(request):
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise PermissionError("Sign in first")
    user = UserData(DB, auth.read_session(header[7:].strip()))
    if user.profile() is None:
        raise PermissionError("This account no longer exists; sign in again")
    return user


def today_for(user):
    return datetime.now(ZoneInfo(user.settings().get("timezone") or "UTC")).date()


def iso_day(value, today, what="date"):
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        raise ValueError(f"Use a YYYY-MM-DD {what}") from None
    if day > today:
        raise ValueError("Can't log a future date")
    if day.year < 2000:
        raise ValueError("That date is too far back")
    return day.isoformat()


async def body_of(request):
    try:
        data = await request.json()
    except ValueError:
        raise ValueError("Send a JSON body") from None
    if not isinstance(data, dict):
        raise ValueError("Send a JSON object")
    return data


def spend_ai(user, today):
    if unlimited(user):
        return UNLIMITED
    left = user.use_ai(today.isoformat(), AI_DAILY_LIMIT)
    if left is None:
        raise QuotaExceeded(f"You've used today's {AI_DAILY_LIMIT} AI estimates. Quick Add and typing values yourself still work; "
                            "the count resets at midnight.")
    return left


def next_day(day):
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


# ---------- account ----------

@app.post("/v1/auth/google")
async def sign_in(request: Request):
    data = await body_of(request)
    uid, email = auth.verify_google_id_token(data.get("id_token"))
    user = UserData(DB, uid)
    tz = check_timezone(data["timezone"]) if data.get("timezone") else None
    new = user.create_or_touch(email, tz)
    return {"token": auth.issue_session(uid), "new_user": new, "email": email, "settings": user.settings(),
            "health": health.status(user)}


@app.get("/v1/me")
def me(request: Request):
    user = current(request)
    today = today_for(user)
    return {"email": user.profile().get("email"), "today": today.isoformat(), "settings": user.settings(),
            "health": health.status(user), "ai_left": ai_left(user, today), "ai_limit": AI_DAILY_LIMIT}


@app.put("/v1/settings")
async def put_settings(request: Request):
    user = current(request)
    return {"settings": user.update_settings(await body_of(request))}


@app.delete("/v1/account")
def delete_account(request: Request):
    user = current(request)
    health.disconnect(user)
    user.delete_everything()
    return {"deleted": True}


@app.get("/v1/export.csv")
def export(request: Request):
    user = current(request)
    out = io.StringIO()
    writer = csv.writer(out)
    columns = ["date", "meal", "food", "quantity", "status", *NUMBER_FIELDS, "source", "notes"]
    writer.writerow(columns + ["sources"])
    for m in user.meals(None, None):
        writer.writerow(["" if m.get(c) is None else m.get(c) for c in columns] + [" ".join(s["url"] for s in m.get("sources") or [])])
    writer.writerow([])
    writer.writerow(["date", *BODY_FIELDS])
    for day, b in sorted(user.body().items()):
        writer.writerow([day, *["" if b.get(k) is None else b.get(k) for k in BODY_FIELDS]])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="bodycontext-export.csv"'})


# ---------- Google Health ----------

@app.post("/v1/health/connect")
async def health_connect(request: Request):
    user = current(request)
    data = await body_of(request)
    scopes = health.connect(user, data.get("server_auth_code"))
    warnings = health.sync(user, today_for(user).isoformat(), force=True)
    return {"health": health.status(user), "scopes": scopes, "warnings": warnings}


@app.delete("/v1/health")
def health_disconnect(request: Request):
    user = current(request)
    health.disconnect(user)
    return {"health": health.status(user)}


@app.post("/v1/health/sync")
def health_sync(request: Request):
    user = current(request)
    warnings = health.sync(user, today_for(user).isoformat(), force=True)
    return {"health": health.status(user), "warnings": warnings}


# ---------- food log ----------

def current_usuals(user, today):
    """Quick Add ranking, cached on the profile and rebuilt after you log something new."""
    profile = user.profile() or {}
    cached = profile.get("usuals") or {}
    computed = cached.get("computed_at")
    age = datetime.now(timezone.utc) - datetime.fromisoformat(computed) if computed else None
    fresh = age is not None and age < timedelta(hours=12) and (not profile.get("usuals_dirty") or age < timedelta(minutes=2))
    if fresh and cached.get("day") == today:
        return cached.get("items", [])
    since = (date.fromisoformat(today) - timedelta(days=60)).isoformat()  # 60 days: older weights are < 0.3%
    entries = [{**m, "status": m.get("status", "Consumed")} for m in user.meals(since, None)]
    items = usuals.build(entries, today)
    user.set_fields(usuals={"items": items, "computed_at": datetime.now(timezone.utc).isoformat(), "day": today}, usuals_dirty=False)
    return items


def recent_for_prompt(user, today):
    def n(v):
        return "?" if v is None else f"{v:g}"
    since = (date.fromisoformat(today) - timedelta(days=3)).isoformat()
    return "\n".join(f"- {e['date']} | {e.get('meal', '')} | {e['food']} | {e.get('quantity', '')} | {n(e.get('kcal'))} kcal, "
                     f"{n(e.get('protein_g'))} g P" + (f" | {e['notes'][:220]}" if e.get("notes") else "")
                     for e in user.meals(since, None)[-60:])


def public_meal(m):
    return {k: m.get(k) for k in ("id", "date", "meal", "food", "quantity", "status", "source", "notes", "sources", *NUMBER_FIELDS)}


@app.get("/v1/day")
def day_view(request: Request, day: str = ""):
    user = current(request)
    today = today_for(user)
    day = iso_day(day, today) if day else today.isoformat()
    entries = [public_meal(m) for m in user.meals(day, next_day(day))]
    info = user.day(day)
    profile = user.profile() or {}
    wearable = user.wearable(day, next_day(day)).get(day) or {}
    steps = wearable.get("steps")
    return {"date": day, "today": today.isoformat(), "entries": entries, "totals": day_totals(entries),
            "finished": bool(info.get("finished")), "usuals": current_usuals(user, today.isoformat()),
            "meals": user.meal_names(today.isoformat()), "goal": user.settings().get("goal"),
            "last_food_day": profile.get("last_food_day"), "steps": steps,
            "burn": wearable.get("total_burn_kcal"), "sleep_hours": wearable.get("longest_sleep_hours"),
            "ai_left": ai_left(user, today), "ai_limit": AI_DAILY_LIMIT}


@app.post("/v1/log/parse")
async def parse_food(request: Request):
    user = current(request)
    data = await body_of(request)
    today = today_for(user)
    text, image, drafts = str(data.get("text") or ""), data.get("image"), data.get("drafts") or []
    if not text.strip() and not image:
        raise ValueError("Type, say, or photograph what you ate")
    meals = [str(m)[:60] for m in data.get("meals") or user.meal_names(today.isoformat())][:12]
    meal_ai.clean_drafts(drafts)  # reject a bad request before it uses up an AI estimate
    left = spend_ai(user, today)
    items = meal_ai.extract(text, image, meals, user.settings().get("diet") or None,
                            usuals.for_prompt(current_usuals(user, today.isoformat())), recent_for_prompt(user, today.isoformat()),
                            drafts=drafts)
    return {"items": items, "ai_left": left}


@app.post("/v1/log")
async def save_food(request: Request):
    user = current(request)
    data = await body_of(request)
    day = iso_day(data.get("date"), today_for(user))
    raw = data.get("items") or []
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        raise ValueError("Save between 1 and 20 items at a time")
    ids = user.add_meals(day, [clean_item(i) for i in raw])
    return {"ids": ids, "date": day, "totals": {k: user.day(day).get(k) for k in NUMBER_FIELDS}}


@app.patch("/v1/log/{meal_id}")
async def update_food(meal_id: str, request: Request):
    user = current(request)
    data = await body_of(request)
    item = clean_item(data.get("item") or {})
    day = iso_day(data["date"], today_for(user)) if data.get("date") else None
    old = user.meal(meal_id)
    item["source"] = old.get("source", "manual") if item["source"] == "manual" else item["source"]
    user.update_meal(meal_id, item, day)
    return {"id": meal_id, "date": day or old["date"]}


@app.delete("/v1/log/{meal_id}")
def delete_food(meal_id: str, request: Request):
    user = current(request)
    old = user.delete_meal(meal_id)
    return {"deleted": old["food"], "date": old["date"]}


@app.post("/v1/day/finish")
async def finish_day(request: Request):
    user = current(request)
    data = await body_of(request)
    day = iso_day(data.get("date"), today_for(user))
    user.set_finished(day, data.get("finished", True) is not False)
    return {"date": day, "finished": bool(user.day(day).get("finished"))}


# ---------- trends ----------

def trend_window(store, range_, month, today):
    """(start, end exclusive, label). Trends end yesterday: today's food log isn't finished."""
    end = today
    if month:
        try:
            first = date.fromisoformat(month + "-01")
        except ValueError:
            raise ValueError("Month must look like 2026-07") from None
        nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        if first >= end:
            raise ValueError("Pick a month that has already started")
        return first, min(nxt, end), first.strftime("%B %Y")
    if range_ == "max":
        first = store.first_day("nutrition") or (end - timedelta(days=28)).isoformat()
        start = min(date.fromisoformat(first), end - timedelta(days=7))
        return max(start, end - timedelta(days=1095)), end, "All time"
    if range_ not in RANGES:
        raise ValueError("Range must be 7, 14, 28, 3m, 6m, 9m or max")
    return end - timedelta(days=RANGES[range_]), end, None


@app.get("/v1/dashboard")
def dashboard(request: Request, range: str = "14", month: str = ""):
    user = current(request)
    today = today_for(user)
    store = ReportStore(user, today.isoformat())
    start, end, label = trend_window(store, range, month, today)
    problems = health.sync(user, today.isoformat(), history_from=start.isoformat())
    context = report(store, end.isoformat(), (end - start).days, user.settings().get("goal"))
    context["today_body"] = user.body(today.isoformat(), next_day(today.isoformat())).get(today.isoformat()) if end == today else None
    context["first_day"] = store.first_day("nutrition")
    shown = (end - start).days
    context["view"] = {"start": start.isoformat(), "end": end.isoformat(), "days": shown, "label": label,
                       "by": "week" if shown > 31 else "day"}
    context["warnings"] = problems + context["warnings"]
    context["health"] = health.status(user)
    return context


# ---------- body ----------

def clean_body(data, today):
    out = {"date": iso_day(data.get("date") or today.isoformat(), today)}
    for key in BODY_FIELDS:
        value = data.get(key)
        if value in (None, ""):
            out[key] = None
            continue
        value = float(value)
        lo, hi = BODY_LIMITS[key]
        if not lo <= value <= hi:
            raise ValueError(f"{key.split('_')[0].capitalize()} looks wrong: use {lo}–{hi} ({key.split('_')[-1]})")
        out[key] = round(value, 2)
    if all(out[k] is None for k in BODY_FIELDS):
        raise ValueError("Enter a weight, waist or body fat value")
    return out


@app.get("/v1/body")
def body_view(request: Request):
    user = current(request)
    today = today_for(user)
    problems = health.sync(user, today.isoformat())
    since = (today - timedelta(days=400)).isoformat()
    mine = user.body(since, None)
    composition = body_composition(mine, user.wearable(since, None))
    entries = [{**{k: b.get(k) for k in BODY_FIELDS}, "date": d, "source": "you"} for d, b in mine.items()]
    fitbit = [{"date": c["date"], "weight_kg": c["weight_kg"], "waist_cm": None, "body_fat_pct": c["body_fat_pct"], "source": "fitbit"}
              for c in composition if c["source"] == "fitbit" and c["date"] not in mine]
    listed = sorted(entries + fitbit, key=lambda e: e["date"], reverse=True)[:60]
    status = health.status(user)
    return {"today": today.isoformat(), "entries": listed, "composition": composition,
            "fitbit_body_connected": bool(status.get("body")), "warnings": problems}


@app.post("/v1/body")
async def body_save(request: Request):
    user = current(request)
    return user.save_body(clean_body(await body_of(request), today_for(user)))


@app.delete("/v1/body/{day}")
def body_delete(day: str, request: Request):
    user = current(request)
    user.delete_body(iso_day(day, today_for(user)))
    return {"deleted": day}


# ---------- chat ----------

@app.post("/v1/chat")
async def chat(request: Request):
    user = current(request)
    data = await body_of(request)
    if data.get("allow") is not True:
        raise ValueError("Allow sending your daily summaries to OpenAI first")
    days = int(data.get("days", 14))
    if days not in (7, 14, 28):
        raise ValueError("days must be 7, 14 or 28")
    question = str(data.get("question", ""))
    if not question.strip() or len(question) > coach.MAX_QUESTION:
        raise ValueError(f"Keep questions under {coach.MAX_QUESTION} characters")
    today = today_for(user)
    if coach.off_topic(question):  # answered without calling the model, and doesn't use up an AI use
        return {"answer": coach.OFF_TOPIC_REPLY, "ai_left": ai_left(user, today)}
    left = spend_ai(user, today)
    context = report(ReportStore(user, today.isoformat()), today.isoformat(), days, user.settings().get("goal"))
    history = [m for m in data.get("history", []) if isinstance(m, dict)][-8:]
    return {"answer": ask(context, question, history=history, allow_sensitive=True), "ai_left": left}


# ---------- public pages (Play Store listing needs these URLs) ----------

@app.get("/health")  # /healthz is reserved by Cloud Run
def healthz():
    return {"ok": True}


@app.get("/privacy")
def privacy():
    return HTMLResponse(page("privacy.html"))


@app.get("/delete-account")
def delete_account_page():
    return HTMLResponse(page("delete-account.html"))


def page(name):
    return ((PAGES / name).read_text().replace("{{CONTACT}}", os.getenv("CONTACT_EMAIL", "support@example.com"))
            .replace("{{UPDATED}}", os.getenv("PRIVACY_UPDATED", "2026-12-22")))


# ---------- local development only ----------

if os.getenv("DB") == "memory" and os.getenv("ALLOW_DEV_LOGIN") == "1":
    from . import devtools

    if os.getenv("FAKE_AI") == "1":
        meal_ai.extract = devtools.fake_extract

    @app.post("/v1/auth/dev")
    async def dev_sign_in(request: Request):
        data = await body_of(request)
        email = str(data.get("email") or "dev@example.com").lower()[:80]
        uid = "dev-" + "".join(c for c in email if c.isalnum())[:40]
        user = UserData(DB, uid)
        tz = check_timezone(data["timezone"]) if data.get("timezone") else None
        new = user.create_or_touch(email, tz)
        if new and data.get("seed"):
            devtools.seed(user, today_for(user).isoformat())
        return {"token": auth.issue_session(uid), "new_user": new, "email": email, "settings": user.settings(),
                "health": health.status(user)}
