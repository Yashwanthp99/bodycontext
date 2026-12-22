from __future__ import annotations

import json
import os
import random
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .core import number, parse_table
from .daily_log import parse_daily_log

HEALTH_ROOT = "https://health.googleapis.com/v4/users/me/dataTypes/"
# Read + write: the phone app appends food rows. It only touches the configured Daily Log tab.
SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
ACTIVITY_SCOPE = "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly"
SLEEP_SCOPE = "https://www.googleapis.com/auth/googlehealth.sleep.readonly"
# Optional: weight and body fat from a Fitbit scale or the Fitbit app. Older sign-ins
# without it keep working; body measurements are simply skipped until you sign in again.
BODY_METRICS_SCOPE = "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly"
OPTIONAL_SCOPES = {"health": [BODY_METRICS_SCOPE]}


class APIError(RuntimeError):
    pass


def request_json(url, *, token, body=None, retry=True, method=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(4 if retry else 1):
        try:
            with urlopen(Request(url, data=data, headers=headers, method=method), timeout=45) as response:
                return json.load(response)
        except HTTPError as exc:
            if retry and exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                retry_after = exc.headers.get("Retry-After", "")
                delay = min(float(retry_after), 30) if retry_after.isdigit() else (2**attempt + random.random())
                time.sleep(delay)
                continue
            # Never log response bodies, URLs, tokens, or account identifiers.
            hint = " Reauthorize the required scopes or check API enablement." if exc.code in (401, 403) else ""
            raise APIError(f"API request failed (HTTP {exc.code}).{hint}") from None
        except (URLError, TimeoutError):
            raise APIError("API network request failed; no data was replaced.") from None
    raise APIError("Retry limit reached")


def private_write(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def scopes(config, provider):
    if provider == "sheets":
        return [SHEETS_SCOPE]
    return [ACTIVITY_SCOPE] + ([SLEEP_SCOPE] if config["health"].get("sleep_enabled", True) else [])


def authorize(config, provider):
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_secrets_file(config["oauth_client_file"], scopes(config, provider), autogenerate_code_verifier=True)
    credentials = flow.run_local_server(host="localhost", port=8765, open_browser=True, prompt="consent", timeout_seconds=180)
    granted = set(credentials.granted_scopes or credentials.scopes or [])
    if not set(scopes(config, provider)).issubset(granted):
        raise APIError("Some required permissions were declined. Disable sleep in config if unwanted, then reconnect.")
    if not credentials.refresh_token:
        raise APIError("No refresh token returned; reconnect with consent for offline access")
    private_write(Path(config["private_dir"]) / f"{provider}_token.json", credentials.to_json())


def access_token(config, provider):
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2.credentials import Credentials
    path = Path(config["private_dir"]) / f"{provider}_token.json"
    if not path.exists():
        raise APIError(f"Connect {provider} first: python -m bodycontext authorize {provider}")
    info = json.loads(path.read_text())
    stored = info.get("scopes") or []
    if isinstance(stored, str):
        stored = stored.split()
    needed = scopes(config, provider)
    if not set(needed) <= set(stored):
        raise APIError("Required scopes changed; reconnect this provider")
    needed = needed + [s for s in OPTIONAL_SCOPES.get(provider, []) if s in stored]
    # Google Health rejects access tokens that also carry other scopes (e.g. Sheets),
    # so mint a token limited to this provider's scopes from the shared refresh token.
    narrowed = set(stored) != set(needed)
    credentials = Credentials.from_authorized_user_info(info, scopes=needed)
    if narrowed or not credentials.valid:
        if not credentials.refresh_token:
            raise APIError("Missing refresh token; reconnect this provider")
        try:
            credentials.refresh(GoogleRequest())
        except Exception:
            raise APIError("Google token refresh failed; reconnect (testing tokens may expire after 7 days).") from None
        private_write(path, credentials.to_json())
    return credentials.token


def has_scope(config, provider, scope):
    path = Path(config["private_dir"]) / f"{provider}_token.json"
    if not path.exists():
        return False
    stored = json.loads(path.read_text()).get("scopes") or []
    return scope in (stored.split() if isinstance(stored, str) else stored)


def sample_date(sample_time):
    """Local calendar date of a weigh-in (civil time if given, else physical time + offset)."""
    if sample_time.get("civilTime"):
        return civil_date(sample_time["civilTime"])
    moment = datetime.fromisoformat(sample_time["physicalTime"].replace("Z", "+00:00"))
    offset = int(float(str(sample_time.get("utcOffset", "0s")).rstrip("s") or 0))
    return (moment + timedelta(seconds=offset)).date().isoformat()


def fetch_body_metrics(token, start, end):
    """Fitbit weight (kg) and body fat (%) per local day, latest reading of the day; end exclusive.

    Scales log a few points a day at most, so list everything and keep the window.
    """
    days = {}
    for data_type, field, value_key, column, scale in (("weight", "weight", "weightGrams", "fitbit_weight_kg", 0.001),
                                                       ("body-fat", "bodyFat", "percentage", "fitbit_body_fat_pct", 1)):
        latest = {}
        for point in pages(token, HEALTH_ROOT + data_type + "/dataPoints", params={"pageSize": 25}):
            sample = point.get(field) or {}
            if value_key not in sample or "sampleTime" not in sample:
                continue
            day = sample_date(sample["sampleTime"])
            if not start <= day < end:
                continue
            stamp = sample["sampleTime"].get("physicalTime", "")
            if day not in latest or stamp >= latest[day][0]:
                latest[day] = (stamp, round(number(sample[value_key], column) * scale, 2))
        for day, (_, value) in latest.items():
            days.setdefault(day, {"date": day})[column] = value
    return sorted(days.values(), key=lambda r: r["date"])


def sheet_values(token, spreadsheet_id, selected_range, date_render="FORMATTED_STRING", value_render="UNFORMATTED_VALUE"):
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{quote(spreadsheet_id, safe='')}/values/{quote(selected_range, safe='')}"
    url += "?" + urlencode({"valueRenderOption": value_render, "dateTimeRenderOption": date_render})
    return request_json(url, token=token).get("values", [])


def sheet_grid(token, spreadsheet_id, selected_range):
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{quote(spreadsheet_id, safe='')}"
    fields = ("sheets(properties(sheetId,title,gridProperties(rowCount)),"
              "data(startRow,startColumn,rowData(values(formattedValue,effectiveValue,effectiveFormat(backgroundColor,backgroundColorStyle)))))")
    return request_json(url + "?" + urlencode({"ranges": selected_range, "fields": fields}), token=token)


def fetch_sheets(config, token, today=None):
    cfg = config["sheets"]
    if not cfg["spreadsheet_id"] or cfg["spreadsheet_id"].startswith("YOUR_"):
        raise ValueError("Set sheets.spreadsheet_id in config.json")
    result = {}
    mode = cfg.get("nutrition_input", "daily_summary")
    if mode not in ("daily_summary", "meal_log"):
        raise ValueError("nutrition_input must be daily_summary or meal_log")
    for kind in ("nutrition", "body"):
        selected = cfg.get(kind + "_range")
        if selected:
            if kind == "nutrition" and mode == "meal_log":
                local_today = today or datetime.now(ZoneInfo(config["timezone"])).date().isoformat()
                result[kind] = parse_daily_log(sheet_grid(token, cfg["spreadsheet_id"], selected), cfg["nutrition_columns"], local_today,
                                              cfg.get("separator_color_rgb", [74, 134, 232]))
            elif kind == "body":
                # The Body tab is optional and may not exist yet; never let it block the food sync.
                try:
                    values = iso_dates(sheet_values(token, cfg["spreadsheet_id"], selected, "SERIAL_NUMBER"), cfg["body_columns"]["date"])
                    result[kind] = parse_table(values, cfg[kind + "_columns"], kind) if len(values) > 1 else []
                except (APIError, ValueError) as exc:
                    hint = " (open the app's Body tab once to create it)" if "HTTP 400" in str(exc) else ""
                    result.setdefault("_warnings", []).append(f"Body tab not read: {exc}{hint}")
            else:
                result[kind] = parse_table(sheet_values(token, cfg["spreadsheet_id"], selected), cfg[kind + "_columns"], kind)
    return result


def iso_dates(values, date_label):
    """Turn Sheets date serials in the date column into YYYY-MM-DD text."""
    if not values or date_label not in [str(v).strip() for v in values[0]]:
        return values
    index = [str(v).strip() for v in values[0]].index(date_label)
    out = [values[0]]
    for row in values[1:]:
        row = list(row)
        if index < len(row) and isinstance(row[index], (int, float)) and not isinstance(row[index], bool):
            row[index] = (date(1899, 12, 30) + timedelta(days=int(row[index]))).isoformat()
        out.append(row)
    return out


def civil(day):
    day = date.fromisoformat(day)
    return {"date": {"year": day.year, "month": day.month, "day": day.day}}


def civil_date(value):
    fields = value["date"] if "date" in value else value
    return date(int(fields["year"]), int(fields["month"]), int(fields["day"])).isoformat()


def local_end_date(interval):
    """Local calendar date a sleep session ended (the morning you woke up)."""
    if "civilEndTime" in interval:
        return civil_date(interval["civilEndTime"])
    end = datetime.fromisoformat(interval["endTime"].replace("Z", "+00:00"))
    offset = int(float(str(interval.get("endUtcOffset", "0s")).rstrip("s") or 0))
    return (end + timedelta(seconds=offset)).date().isoformat()


def pages(token, url, body=None, params=None, key="dataPoints"):
    seen = set()
    next_token = None
    while True:
        query, payload = dict(params or {}), dict(body) if body is not None else None
        if next_token:
            (payload if payload is not None else query)["pageToken"] = next_token
        response = request_json(url + ("?" + urlencode(query) if query else ""), token=token, body=payload)
        for point in response.get(key, []):
            yield point
        next_token = response.get("nextPageToken")
        if not next_token:
            break
        if next_token in seen:
            raise APIError("API returned a repeated page token")
        seen.add(next_token)


def fetch_health(token, start, end, sleep_enabled=True):
    """Civil days; end exclusive. Use provider rollups for reconciled totals."""
    cursor, stop = date.fromisoformat(start), date.fromisoformat(end)
    if cursor >= stop:
        raise ValueError("Health sync start must precede end")
    rows = {}
    def row_for(day):
        if not start <= day < end:
            raise APIError("API returned a date outside the requested window")
        return rows.setdefault(day, {"date": day})
    while cursor < stop:
        chunk_end = min(cursor + timedelta(days=14), stop)
        body = {"range": {"start": civil(cursor.isoformat()), "end": civil(chunk_end.isoformat())}, "windowSizeDays": 1}
        for data_type, field, numeric, column in (
            ("steps", "steps", "countSum", "steps"),
            ("total-calories", "totalCalories", "kcalSum", "total_burn_kcal"),
        ):
            for point in pages(token, HEALTH_ROOT + data_type + "/dataPoints:dailyRollUp", body=body, key="rollupDataPoints"):
                day = civil_date(point["civilStartTime"])
                # Missing values stay missing; explicit zero is a real observation.
                if field in point and numeric in point[field]:
                    row = row_for(day)
                    if column in row:
                        raise APIError("Duplicate daily rollup; refusing to double-count")
                    row[column] = number(point[field][numeric], column)
        if sleep_enabled:
            query = {"filter": f'sleep.interval.civil_end_time >= "{cursor.isoformat()}" AND sleep.interval.civil_end_time < "{chunk_end.isoformat()}"', "pageSize": 25}
            for point in pages(token, HEALTH_ROOT + "sleep/dataPoints", params=query):
                sleep = point.get("sleep", {})
                if sleep.get("metadata", {}).get("processed") is False:
                    continue
                minutes = sleep.get("summary", {}).get("minutesAsleep")
                if minutes is None:
                    continue
                day = local_end_date(sleep["interval"])
                row = row_for(day)
                duration = round(number(minutes, "minutes asleep") / 60, 3)
                # Deliberately longest sleep session; do not add overlapping sources/naps.
                row["longest_sleep_hours"] = max(duration, row.get("longest_sleep_hours", 0))
        cursor = chunk_end
    return sorted(rows.values(), key=lambda row: row["date"])
