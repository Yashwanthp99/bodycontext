# BodyContext — Play Store version

Food logging (text, voice, nutrition-label camera, home recipes), Quick Add that learns what you eat,
Fitbit / Google Health steps, burn, sleep and smart-scale data, trends, body composition and an AI chat.

This is the **public, multi-user** version. The personal single-user app lives in a separate folder and is not affected.

```
android/      Native Android app (Kotlin, Jetpack Compose)            — Phase 2
bodycontext/  FastAPI backend on Cloud Run, data in Firestore
  web.py        /v1 API (Bearer session tokens from Google sign-in)
  userstore.py  per-user data: meals, day totals, body, wearable, AI quota
  health.py     per-user Google Health connection (encrypted refresh token) and sync
  auth.py       Google ID-token check, session tokens, token encryption
  meal_ai.py    AI food estimates (text, photo, recipes)   usuals.py  Quick Add ranking
  core.py       trends report and body composition         coach.py   chat
  pages/        privacy policy and account-deletion pages (Play Console needs both URLs)
deploy/deploy.sh  one-command deploy to a new Google Cloud project
```

## Run the backend locally
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-web.txt httpx
.venv/bin/python -m unittest discover -s tests
DB=memory SESSION_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") \
GOOGLE_CLIENT_IDS=<web client id> .venv/bin/uvicorn bodycontext.web:app --port 8080
```
`DB=memory` keeps everything in memory (gone on restart) — for development only.

## API summary
| Method | Path | Notes |
|---|---|---|
| POST | /v1/auth/google | `{id_token, timezone}` → `{token, settings, health}` |
| GET | /v1/me, PUT /v1/settings | goals, units, timezone, diet note, AI uses left |
| GET | /v1/day?day= | items, totals, Quick Add, meals, steps |
| POST | /v1/log/parse | AI estimate (counts toward the daily AI limit) |
| POST | /v1/log · PATCH/DELETE /v1/log/{id} | save · edit (incl. date) · delete |
| POST | /v1/day/finish | `{date, finished}` |
| GET | /v1/dashboard?range=7\|14\|28\|3m\|6m\|9m\|max&month=YYYY-MM | trends |
| GET/POST | /v1/body · DELETE /v1/body/{date} | measurements + composition |
| POST | /v1/chat | AI (counts toward the limit) |
| POST | /v1/health/connect · /v1/health/sync · DELETE /v1/health | Fitbit / Google Health |
| GET | /v1/export.csv · DELETE /v1/account | export · delete everything |
| GET | /privacy · /delete-account | public pages |
