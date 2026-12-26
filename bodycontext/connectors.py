from __future__ import annotations

import json
import random
import time
from datetime import date, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .core import number

HEALTH_ROOT = "https://health.googleapis.com/v4/users/me/dataTypes/"
ACTIVITY_SCOPE = "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly"
SLEEP_SCOPE = "https://www.googleapis.com/auth/googlehealth.sleep.readonly"
# Weight and body fat from a Fitbit scale or the Fitbit app (optional at consent).
BODY_METRICS_SCOPE = "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly"


class APIError(RuntimeError):
    pass


def request_json(url, *, token, body=None, retry=True, method=None, timeout=45):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(4 if retry else 1):
        try:
            with urlopen(Request(url, data=data, headers=headers, method=method), timeout=timeout) as response:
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
