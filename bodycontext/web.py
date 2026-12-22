"""Phone web app: log food, see today's totals, trends, and chat.

Run locally:  python -m uvicorn bodycontext.web:app --port 8080
Environment:  see DEPLOY.md (BASE_URL, ALLOWED_EMAILS, SESSION_SECRET, OPENAI_*).
"""
import hashlib
import json
import os
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import body_sheet, meal_ai, meal_sheet, state, usuals
from .coach import ask
from .connectors import (ACTIVITY_SCOPE, BODY_METRICS_SCOPE, SHEETS_SCOPE, SLEEP_SCOPE, APIError, access_token,
                         fetch_body_metrics, fetch_health, fetch_sheets, has_scope, private_write)
from .core import Store, body_composition, report

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
BASE_URL = os.getenv("BASE_URL", "http://localhost:8080").rstrip("/")
ALLOWED = {e.strip().lower() for e in os.getenv("ALLOWED_EMAILS", "").split(",") if e.strip()}
SHEETS_STALE = timedelta(minutes=15)
HEALTH_STALE = timedelta(hours=6)
HEALTH_SYNC_DAYS = 30

if BASE_URL.startswith("http://localhost") or BASE_URL.startswith("http://127.0.0.1"):
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")  # local testing only
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")  # Google adds openid/email aliases


def load_config():
    path = Path(os.getenv("BODYCONTEXT_CONFIG", "config.json"))
    config = json.loads(path.read_text())
    ZoneInfo(config["timezone"])
    # Weight/waist live in a 'Body' tab the app creates on first use.
    if config["sheets"].get("body_range") in (None, "", "'Body'!A:C"):
        config["sheets"]["body_range"] = "'Body'!A:D"
    config["sheets"].setdefault("body_columns", {"date": "date", "weight_kg": "weight_kg", "waist_cm": "waist_cm"})
    config["sheets"]["body_columns"].setdefault("body_fat_pct", "body_fat_pct")
    if os.getenv("OAUTH_CLIENT_FILE"):
        config["oauth_client_file"] = os.environ["OAUTH_CLIENT_FILE"]
    return config


CONFIG = load_config()
LOCK = threading.RLock()  # one sync or sheet write at a time
state.pull(CONFIG)

secret = os.getenv("SESSION_SECRET")
if not secret:
    raise RuntimeError("Set SESSION_SECRET to a long random string")
app = FastAPI(title="BodyContext", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=secret, max_age=30 * 24 * 3600,
                   same_site="lax", https_only=BASE_URL.startswith("https://"))


def today():
    return datetime.now(ZoneInfo(CONFIG["timezone"])).date()


def login_scopes():
    scopes = ["openid", "https://www.googleapis.com/auth/userinfo.email", SHEETS_SCOPE, ACTIVITY_SCOPE, BODY_METRICS_SCOPE]
    return scopes + ([SLEEP_SCOPE] if CONFIG["health"].get("sleep_enabled", True) else [])


def flow(**kwargs):
    from google_auth_oauthlib.flow import Flow
    return Flow.from_client_secrets_file(CONFIG["oauth_client_file"], scopes=login_scopes(),
                                         redirect_uri=BASE_URL + "/oauth/callback", **kwargs)


def user(request):
    email = request.session.get("user")
    if not email or email not in ALLOWED:
        raise HTTPException(401, "Sign in first")
    return email


def check_post(request):
    # A custom header can't be sent cross-site without CORS, which this app never allows.
    if request.headers.get("x-bodycontext") != "1":
        raise HTTPException(403, "Missing request header")
    return user(request)


@app.exception_handler(ValueError)
async def bad_input(_, exc):
    return JSONResponse({"error": str(exc)}, status_code=400)


@app.exception_handler(APIError)
async def upstream(_, exc):
    message = str(exc)
    reconnect = any(word in message.lower() for word in ("reconnect", "connect sheets", "connect health", "reauthorize"))
    return JSONResponse({"error": message, "reconnect": reconnect}, status_code=409 if reconnect else 502)


# ---------- sign-in ----------

@app.get("/login")
def login(request: Request):
    f = flow(autogenerate_code_verifier=True)
    url, oauth_state = f.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="false")
    request.session["oauth"] = {"state": oauth_state, "verifier": f.code_verifier}
    return RedirectResponse(url)


@app.get("/oauth/callback")
def callback(request: Request, code: str = "", error: str = ""):
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2 import id_token
    saved = request.session.pop("oauth", None)
    oauth_state = request.query_params.get("state", "")
    if error or not code or not saved or saved["state"] != oauth_state:
        return RedirectResponse("/?login=failed")
    f = flow(state=oauth_state)
    f.code_verifier = saved["verifier"]
    f.fetch_token(code=code)
    creds = f.credentials
    info = id_token.verify_oauth2_token(creds.id_token, GoogleRequest(), f.client_config["client_id"])
    email = str(info.get("email", "")).lower()
    if not info.get("email_verified") or email not in ALLOWED:
        return RedirectResponse("/?login=denied")  # nothing stored for other accounts
    # Body measurements (Fitbit scale) is optional: unticking it must not block sign-in.
    if not set(login_scopes()) - {"openid", BODY_METRICS_SCOPE} <= set(creds.granted_scopes or creds.scopes or []):
        return RedirectResponse("/?login=missing-permissions")
    if not creds.refresh_token:
        return RedirectResponse("/?login=no-refresh-token")
    with LOCK:
        for provider in ("sheets", "health"):
            private_write(Path(CONFIG["private_dir"]) / f"{provider}_token.json", creds.to_json())
        state.push(CONFIG)
    request.session["user"] = email
    return RedirectResponse("/")


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    return {"email": user(request), "today": today().isoformat(), "goal": CONFIG.get("goal") or {}}


# ---------- sync ----------

def sync_after_write():
    """Refresh after a successful sheet write. Never report the write as failed because of this."""
    try:
        return sync(force=True, health=False)
    except Exception as exc:  # the rows are already in the sheet
        return [f"Saved to your sheet, but the app couldn't refresh its copy yet: {exc}"]


def last_fetched(store, dataset):
    for item in store.status():
        if item["dataset"] == dataset:
            return datetime.fromisoformat(item["fetched_at"])
    return None


def wearable_rows(start, end, problems):
    """Steps, burn and sleep, plus Fitbit scale weight/body fat when that permission was granted."""
    token = access_token(CONFIG, "health")
    rows = {r["date"]: r for r in fetch_health(token, start, end, CONFIG["health"].get("sleep_enabled", True))}
    if has_scope(CONFIG, "health", BODY_METRICS_SCOPE):
        try:
            for r in fetch_body_metrics(token, start, end):
                rows.setdefault(r["date"], {"date": r["date"]}).update(r)
        except (APIError, KeyError, TypeError, ValueError) as exc:
            problems.append(f"Fitbit weight/body fat not loaded: {exc}")
    return sorted(rows.values(), key=lambda r: r["date"])


def sync(force=False, health=True):
    """Refresh local copies from Sheets and Google Health when they are stale."""
    problems = []
    with LOCK:
        store = Store(CONFIG["database"], "live")
        try:
            now = datetime.now(timezone.utc)
            changed = False
            fetched = last_fetched(store, "nutrition")
            if force or fetched is None or now - fetched > SHEETS_STALE:
                snapshots = fetch_sheets(CONFIG, access_token(CONFIG, "sheets"))
                problems.extend(snapshots.pop("_warnings", []))
                for kind, rows in snapshots.items():
                    store.replace(kind, rows, "google_sheets:" + CONFIG["sheets"][kind + "_range"])
                changed = True
            fetched = last_fetched(store, "wearable")
            if (force and health) or fetched is None or now - fetched > HEALTH_STALE:
                try:
                    end = today()
                    start = end - timedelta(days=HEALTH_SYNC_DAYS)
                    rows = wearable_rows(start.isoformat(), end.isoformat(), problems)
                    store.replace("wearable", rows, "google_health_v4_civil_daily", start.isoformat(), end.isoformat())
                    changed = True
                except (APIError, KeyError, TypeError, ValueError) as exc:
                    # Keep the dashboard usable; the message shows on the Trends tab.
                    problems.append(f"Fitbit sync failed: {exc!r}" if not isinstance(exc, APIError) else f"Fitbit sync failed: {exc}")
        finally:
            store.close()
        if changed:
            state.push(CONFIG)
    return problems


@app.post("/api/sync")
def force_sync(request: Request):
    check_post(request)
    return {"warnings": sync(force=True)}


RANGES = {"7": 7, "14": 14, "28": 28, "3m": 91, "6m": 182, "9m": 273}
HISTORY_KEY = "wearable_history_from_v2"  # v2: history now includes Fitbit weight/body fat


def trend_window(store, range_, month):
    """(start, end exclusive, label). Trends end yesterday: today's food log isn't finished."""
    end = today()
    if month:
        first = date.fromisoformat(month + "-01")
        nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        if first >= end:
            raise ValueError("Pick a month that has already started")
        return first, min(nxt, end), first.strftime("%B %Y")
    if range_ == "max":
        first = store.first_day("nutrition") or (end - timedelta(days=28)).isoformat()
        return min(date.fromisoformat(first), end - timedelta(days=7)), end, "All time"
    if range_ not in RANGES:
        raise ValueError("Range must be 7, 14, 28, 3m, 6m, 9m or max")
    return end - timedelta(days=RANGES[range_]), end, None


def backfill_health(store, start):
    """Fetch older Fitbit days once (regular syncs only refresh the last 30). Returns warnings."""
    have = store.meta(HISTORY_KEY) or (today() - timedelta(days=HEALTH_SYNC_DAYS)).isoformat()
    if start.isoformat() >= have:
        return []
    try:
        problems = []
        rows = wearable_rows(start.isoformat(), have, problems)
        store.replace("wearable", rows, "google_health_v4_civil_daily", start.isoformat(), have)
        store.set_meta(HISTORY_KEY, start.isoformat())
        state.push(CONFIG)
        return problems
    except (APIError, KeyError, TypeError, ValueError) as exc:
        return [f"Older Fitbit history couldn't be loaded yet: {exc}"]


@app.get("/api/dashboard")
def dashboard(request: Request, days: int = 0, range: str = "", month: str = ""):
    user(request)
    range_ = range or (str(days) if days else "14")
    problems = sync()
    with LOCK:
        store = Store(CONFIG["database"], "live")
        try:
            start, end, label = trend_window(store, range_, month)
            problems += backfill_health(store, start)
            context = report(store, end.isoformat(), (end - start).days, CONFIG.get("goal"))
            # Today's weigh-in is final even though today's food isn't, so ranges ending today show it.
            context["today_body"] = store.rows("body", today().isoformat(), (today() + timedelta(days=1)).isoformat()).get(today().isoformat()) if end == today() else None
            context["first_day"] = store.first_day("nutrition")
        finally:
            store.close()
    days_shown = (end - start).days
    context["view"] = {"start": start.isoformat(), "end": end.isoformat(), "days": days_shown, "label": label,
                       "by": "week" if days_shown > 31 else "day"}
    context["warnings"] = problems + context["warnings"]
    return context


# ---------- food log ----------

# Re-ranked from the sheet every time the Log tab loads, so Quick Add follows what you eat lately.
USUALS = {"at": None, "items": [], "recent": []}


def remember_usuals(layout):
    USUALS["items"] = usuals.build(layout["entries"], today().isoformat())
    since = (today() - timedelta(days=3)).isoformat()
    USUALS["recent"] = [e for e in layout["entries"] if e["date"] >= since][-60:]
    USUALS["at"] = datetime.now(timezone.utc)
    return USUALS["items"]


def current_usuals():
    if USUALS["at"] is None or datetime.now(timezone.utc) - USUALS["at"] > timedelta(minutes=30):
        with LOCK:
            remember_usuals(meal_sheet.load(access_token(CONFIG, "sheets"), CONFIG))
    return USUALS["items"]


def recent_for_prompt():
    def n(v):
        return "?" if v is None else f"{v:g}"
    return "\n".join(f"- {e['date']} | {e['meal']} | {e['food']} | {e['quantity']} | {n(e['kcal'])} kcal, {n(e['protein_g'])} g P"
                     + (f" | {e['notes'][:220]}" if e.get("notes") else "") for e in USUALS["recent"])


def totals(entries):
    keys = meal_sheet.NUMBER_FIELDS
    consumed = [e for e in entries if e["status"].casefold() == "consumed"]
    return {k: round(sum(e[k] or 0 for e in consumed), 1) for k in keys}


@app.get("/api/day")
def day_view(request: Request, day: str = ""):
    user(request)
    day = date.fromisoformat(day).isoformat() if day else today().isoformat()
    with LOCK:
        layout = meal_sheet.load(access_token(CONFIG, "sheets"), CONFIG)
    entries = [e for e in layout["entries"] if e["date"] == day]
    usual = remember_usuals(layout)
    return {"usuals": usual, "date": day, "today": today().isoformat(), "entries": entries, "totals": totals(entries),
            "goal": CONFIG.get("goal") or {}, "meals": layout["meals_seen"] or ["Breakfast", "Lunch", "Dinner", "Snack"],
            "last_food_day": layout["last_food_day"], "last_is_separator": layout["last_is_separator"],
            "optional_columns": layout["optional_columns"]}


@app.post("/api/log/parse")
async def parse_food(request: Request):
    check_post(request)
    body = await request.json()
    meals = [str(m)[:60] for m in body.get("meals", [])][:12]
    diet = (CONFIG.get("goal") or {}).get("diet")
    try:
        usual_text, recent_text = usuals.for_prompt(current_usuals()), recent_for_prompt()
    except (APIError, ValueError):
        usual_text = recent_text = ""  # estimating still works without your history
    items = meal_ai.extract(body.get("text", ""), body.get("image"), meals, diet, usual_text, recent_text)
    return {"items": items}


@app.post("/api/log/save")
async def save_food(request: Request):
    check_post(request)
    body = await request.json()
    day = date.fromisoformat(str(body.get("date", ""))).isoformat()
    if day > today().isoformat():
        raise ValueError("Can't log food for a future date")
    raw = body.get("items") or []
    if not 1 <= len(raw) <= 20:
        raise ValueError("Save between 1 and 20 items at a time")
    items = [{**meal_sheet.clean_item(i), "notes": meal_sheet.app_note(i)} for i in raw]
    with LOCK:
        token = access_token(CONFIG, "sheets")
        layout = meal_sheet.load(token, CONFIG)
        # Only close an earlier day automatically; never the day being logged.
        close_previous = bool(body.get("close_previous")) and (layout["last_food_day"] or day) < day
        close_after = bool(body.get("keep_closed")) and day < today().isoformat()
        requests, rows = meal_sheet.build_requests(layout, day, items, CONFIG["sheets"].get("separator_color_rgb", [74, 134, 232]),
                                                   close_previous=close_previous, close_after=close_after)
        meal_sheet.apply(token, CONFIG, requests)
        problems = update_day_summary(token, layout, day, rows)
    sync_problems = sync_after_write()
    return {"rows": rows, "closed_previous": layout["last_food_day"] if close_previous else None, "warnings": problems + sync_problems}


def update_day_summary(token, layout, day, new_rows=()):
    """Keep the day's summary block in the sheet counting every row. Never fails the write itself."""
    columns = CONFIG["sheets"].get("day_summary_columns")
    if not columns:
        return []
    rows = [e["row"] for e in layout["entries"] if e["date"] == day] + list(new_rows)
    if not rows:
        return []
    try:
        requests, note = meal_sheet.summary_requests(token, CONFIG, layout, day, min(rows), columns)
        if requests:
            meal_sheet.apply(token, CONFIG, requests)
        return [note] if note else []
    except (APIError, ValueError, KeyError) as exc:
        return [f"Saved, but the day's summary block in the sheet wasn't updated: {exc}"]


def _entry_request(body):
    day = date.fromisoformat(str(body.get("date", ""))).isoformat()
    row = int(body.get("row", 0))
    if row < 2:
        raise ValueError("Unknown row")
    return day, row, str(body.get("food", ""))


@app.post("/api/log/update")
async def update_food(request: Request):
    check_post(request)
    body = await request.json()
    day, row, food = _entry_request(body)
    item = meal_sheet.clean_item(body.get("item") or {})
    with LOCK:
        token = access_token(CONFIG, "sheets")
        layout = meal_sheet.load(token, CONFIG)
        entry = meal_sheet.find_entry(layout, row, day, food)
        meal_sheet.apply(token, CONFIG, meal_sheet.edit_requests(layout, entry, item))
        problems = update_day_summary(token, layout, day)
    return {"row": row, "warnings": problems + sync_after_write()}


@app.post("/api/log/delete")
async def delete_food(request: Request):
    check_post(request)
    body = await request.json()
    day, row, food = _entry_request(body)
    with LOCK:
        token = access_token(CONFIG, "sheets")
        layout = meal_sheet.load(token, CONFIG)
        entry = meal_sheet.find_entry(layout, row, day, food)
        meal_sheet.apply(token, CONFIG, meal_sheet.delete_requests(layout, entry))
        problems = update_day_summary(token, layout, day)
    return {"deleted": food, "warnings": problems + sync_after_write()}


@app.post("/api/log/finish-day")
def finish_day(request: Request):
    check_post(request)
    with LOCK:
        token = access_token(CONFIG, "sheets")
        layout = meal_sheet.load(token, CONFIG)
        if layout["last_is_separator"] or not layout["last_food_day"]:
            return {"closed": None, "message": "The last day in the sheet is already marked finished"}
        requests, _ = meal_sheet.build_requests(layout, layout["last_food_day"], [], CONFIG["sheets"].get("separator_color_rgb", [74, 134, 232]),
                                                close_after=True)
        meal_sheet.apply(token, CONFIG, requests)
    sync_after_write()
    return {"closed": layout["last_food_day"]}


# ---------- body measurements ----------

@app.get("/api/body")
def body_view(request: Request):
    user(request)
    problems = sync()
    with LOCK:
        token = access_token(CONFIG, "sheets")
        created = body_sheet.ensure_tab(token, CONFIG)
        _, entries = body_sheet.read(token, CONFIG)
        store = Store(CONFIG["database"], "live")
        try:
            since = (today() - timedelta(days=400)).isoformat()
            wearable = store.rows("wearable", since, (today() + timedelta(days=1)).isoformat())
        finally:
            store.close()
    composition = body_composition({e["date"]: e for e in entries if e["date"] >= since}, wearable)
    entries.sort(key=lambda e: e["date"], reverse=True)
    # Fitbit-scale days you didn't log yourself also show in the list.
    mine = {e["date"] for e in entries}
    fitbit = [{"date": c["date"], "weight_kg": c["weight_kg"], "waist_cm": None, "body_fat_pct": c["body_fat_pct"], "source": "fitbit"}
              for c in composition if c["source"] == "fitbit" and c["date"] not in mine]
    listed = sorted(entries + fitbit, key=lambda e: e["date"], reverse=True)[:60]
    return {"today": today().isoformat(), "entries": listed, "created_tab": created, "composition": composition,
            "fitbit_body_connected": has_scope(CONFIG, "health", BODY_METRICS_SCOPE), "warnings": problems}


@app.post("/api/body")
async def body_save(request: Request):
    check_post(request)
    body = await request.json()
    entry = body_sheet.clean(body.get("date"), body.get("weight_kg"), body.get("waist_cm"), today().isoformat(), body.get("body_fat_pct"))
    with LOCK:
        token = access_token(CONFIG, "sheets")
        body_sheet.ensure_tab(token, CONFIG)
        saved = body_sheet.save(token, CONFIG, entry)
    return {**saved, "warnings": sync_after_write()}


# ---------- chat ----------

@app.post("/api/chat")
async def chat(request: Request):
    check_post(request)
    body = await request.json()
    if body.get("allow") is not True:
        raise ValueError("Allow sending your daily summaries to OpenAI first")
    days = int(body.get("days", 14))
    if days not in (7, 14, 28):
        raise ValueError("days must be 7, 14 or 28")
    sync()
    with LOCK:
        store = Store(CONFIG["database"], "live")
        try:
            context = report(store, today().isoformat(), days, CONFIG.get("goal"))
        finally:
            store.close()
    history = [m for m in body.get("history", []) if isinstance(m, dict)][-8:]
    return {"answer": ask(context, str(body.get("question", "")), history=history, allow_sensitive=True)}


# ---------- static app shell ----------

@app.get("/healthz")
def health():
    return {"ok": True}


# Each deploy gets new asset URLs, so phones can't keep running old app code.
ASSET_VERSION = hashlib.sha256(b"".join((STATIC / f).read_bytes() for f in ("app.js", "styles.css"))).hexdigest()[:12]
INDEX_HTML = ((STATIC / "index.html").read_text()
              .replace("/static/app.js", f"/static/app.js?v={ASSET_VERSION}")
              .replace("/static/styles.css", f"/static/styles.css?v={ASSET_VERSION}"))


@app.middleware("http")
async def revalidate_static(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"  # cheap revalidation via ETag
    return response


@app.get("/")
def index():
    return HTMLResponse(INDEX_HTML, headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
