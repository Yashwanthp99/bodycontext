"""Sign-in for the Android app.

The phone signs in with Google (Credential Manager) and sends the Google ID token here once.
We verify it and hand back our own signed session token; every API call carries it as a Bearer token.
"""
import os

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_DAYS = 90


def _signer():
    secret = os.getenv("SESSION_SECRET")
    if not secret or len(secret) < 32:
        raise RuntimeError("Set SESSION_SECRET to a random string of at least 32 characters")
    return URLSafeTimedSerializer(secret, salt="bodycontext-session-v1")


def client_ids():
    """OAuth client IDs whose ID tokens we accept (the web client the Android app requests tokens for)."""
    ids = {c.strip() for c in os.getenv("GOOGLE_CLIENT_IDS", "").split(",") if c.strip()}
    if not ids:
        raise RuntimeError("Set GOOGLE_CLIENT_IDS to your OAuth web client ID")
    return ids


def verify_google_id_token(token):
    """Returns (uid, email). Raises PermissionError for anything not a fresh, verified Google sign-in for our app."""
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token
    if not isinstance(token, str) or not 20 < len(token) < 8192:
        raise PermissionError("Missing Google sign-in token")
    try:
        info = id_token.verify_oauth2_token(token, Request(), audience=None)
    except ValueError:
        raise PermissionError("Google sign-in couldn't be verified; try again") from None
    if info.get("aud") not in client_ids():
        raise PermissionError("This sign-in was issued for a different app")
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise PermissionError("Unexpected sign-in issuer")
    if not info.get("email") or not info.get("email_verified"):
        raise PermissionError("Your Google account email isn't verified")
    return "g" + str(info["sub"]), str(info["email"]).lower()


def issue_session(uid):
    return _signer().dumps({"uid": uid})


def read_session(token):
    try:
        data = _signer().loads(token, max_age=SESSION_DAYS * 24 * 3600)
    except SignatureExpired:
        raise PermissionError("Your session expired; sign in again") from None
    except BadSignature:
        raise PermissionError("Sign in first") from None
    return data["uid"]


def _fernet():
    from cryptography.fernet import Fernet
    key = os.getenv("TOKEN_KEY")
    if not key:
        raise RuntimeError("Set TOKEN_KEY (a Fernet key) to store Google Health tokens")
    return Fernet(key.encode())


def encrypt(text):
    return _fernet().encrypt(text.encode()).decode()


def decrypt(text):
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(text.encode()).decode()
    except InvalidToken:
        raise PermissionError("Stored Google Health connection can't be read; reconnect it") from None
