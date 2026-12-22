"""Per-user Google Health (Fitbit) connection: store the refresh token, mint access tokens, sync days."""
import json
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import auth
from .connectors import ACTIVITY_SCOPE, BODY_METRICS_SCOPE, SLEEP_SCOPE, APIError, fetch_body_metrics, fetch_health

TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SCOPES = [ACTIVITY_SCOPE, SLEEP_SCOPE, BODY_METRICS_SCOPE]
STALE = timedelta(hours=6)
SYNC_DAYS = 30
_cache = {}  # uid -> (access_token, expires_at); per instance, never persisted
_lock = threading.Lock()


def _client():
    cid, secret = os.getenv("GOOGLE_WEB_CLIENT_ID"), (os.getenv("GOOGLE_WEB_CLIENT_SECRET") or "").strip()
    if secret.startswith("{"):  # the whole client JSON downloaded from Google Cloud also works
        try:
            info = json.loads(secret)
            info = info.get("web") or info.get("installed") or info
            secret, cid = info.get("client_secret", ""), cid or info.get("client_id")
        except ValueError:
            secret = ""
    if not cid or not secret:
        raise RuntimeError("Set GOOGLE_WEB_CLIENT_ID and GOOGLE_WEB_CLIENT_SECRET")
    return cid, secret


def _post_form(url, fields):
    request = Request(url, data=urlencode(fields).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"{}")
    except HTTPError as exc:
        try:
            detail = json.loads(exc.read() or b"{}")
        except ValueError:
            detail = {}
        raise APIError(f"Google rejected the request ({detail.get('error', exc.code)})") from None


def connect(user, server_auth_code):
    """Exchange the one-time code from the phone for a long-lived refresh token."""
    if not isinstance(server_auth_code, str) or not 10 < len(server_auth_code) < 2048:
        raise ValueError("Missing Google Health authorization code")
    cid, secret = _client()
    token = _post_form(TOKEN_URL, {"code": server_auth_code, "client_id": cid, "client_secret": secret,
                                   "grant_type": "authorization_code", "redirect_uri": os.getenv("GOOGLE_REDIRECT_URI", "")})
    granted = set(str(token.get("scope", "")).split())
    if ACTIVITY_SCOPE not in granted:
        raise ValueError("Allow access to activity (steps and calories) to connect Fitbit")
    if not token.get("refresh_token"):
        raise ValueError("Google didn't return a lasting connection; remove the app's access in your Google account and try again")
    user.set_fields(health={"refresh_token": auth.encrypt(token["refresh_token"]), "scopes": sorted(granted),
                            "connected_at": datetime.now(timezone.utc).isoformat()},
                    wearable_synced_at=None, wearable_history_from=None)
    with _lock:
        _cache[user.uid] = (token.get("access_token"), time.time() + int(token.get("expires_in", 0)) - 120)
    return sorted(granted)


def status(user):
    health = (user.profile() or {}).get("health")
    if not health:
        return {"connected": False}
    scopes = health.get("scopes", [])
    return {"connected": True, "connected_at": health.get("connected_at"), "sleep": SLEEP_SCOPE in scopes,
            "body": BODY_METRICS_SCOPE in scopes, "last_sync": (user.profile() or {}).get("wearable_synced_at")}


def disconnect(user):
    health = (user.profile() or {}).get("health")
    if health:
        try:
            _post_form(REVOKE_URL, {"token": auth.decrypt(health["refresh_token"])})
        except (APIError, PermissionError, OSError):
            pass  # already revoked or unreadable; forgetting it below is what matters
    user.set_fields(health=None, wearable_synced_at=None, wearable_history_from=None)
    with _lock:
        _cache.pop(user.uid, None)


def access_token(user):
    with _lock:
        cached = _cache.get(user.uid)
    if cached and cached[0] and cached[1] > time.time():
        return cached[0]
    health = (user.profile() or {}).get("health")
    if not health:
        raise APIError("Connect Fitbit / Google Health first")
    cid, secret = _client()
    try:
        token = _post_form(TOKEN_URL, {"refresh_token": auth.decrypt(health["refresh_token"]), "client_id": cid,
                                       "client_secret": secret, "grant_type": "refresh_token"})
    except APIError as exc:
        if "invalid_grant" in str(exc):
            user.set_fields(health=None)
            raise APIError("Your Fitbit / Google Health connection was removed or expired; reconnect it in Settings") from None
        raise
    with _lock:
        _cache[user.uid] = (token["access_token"], time.time() + int(token.get("expires_in", 3600)) - 120)
    return token["access_token"]


def _rows(user, scopes, start, end, problems):
    token = access_token(user)
    rows = {r["date"]: r for r in fetch_health(token, start, end, SLEEP_SCOPE in scopes)}
    if BODY_METRICS_SCOPE in scopes:
        try:
            for r in fetch_body_metrics(token, start, end):
                rows.setdefault(r["date"], {"date": r["date"]}).update(r)
        except (APIError, KeyError, TypeError, ValueError) as exc:
            problems.append(f"Fitbit weight/body fat not loaded: {exc}")
    return sorted(rows.values(), key=lambda r: r["date"])


def sync(user, today, force=False, history_from=None):
    """Refresh the last 30 days when stale, and older days once when a long range needs them. Returns warnings."""
    profile = user.profile() or {}
    health = profile.get("health")
    if not health or health.get("refresh_token") == "dev":
        return []
    problems = []
    scopes = health.get("scopes", [])
    synced = profile.get("wearable_synced_at")
    try:
        end = date.fromisoformat(today)
        if force or not synced or datetime.now(timezone.utc) - datetime.fromisoformat(synced) > STALE:
            start = (end - timedelta(days=SYNC_DAYS)).isoformat()
            # Include today: steps so far are useful on the Log tab.
            stop = (end + timedelta(days=1)).isoformat()
            user.replace_wearable(_rows(user, scopes, start, stop, problems), start, stop)
            user.set_fields(wearable_synced_at=datetime.now(timezone.utc).isoformat(),
                            wearable_history_from=profile.get("wearable_history_from") or start)
            profile = user.profile() or {}
        have = profile.get("wearable_history_from")
        if history_from and have and history_from < have:
            user.replace_wearable(_rows(user, scopes, history_from, have, problems), history_from, have)
            user.set_fields(wearable_history_from=history_from)
    except (APIError, KeyError, TypeError, ValueError) as exc:
        problems.append(f"Fitbit sync failed: {exc}")
    return problems
