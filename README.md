# BodyContext

**Food log + Fitbit / Google Health, side by side.** Log what you eat by typing, talking, photographing a nutrition label or describing a home recipe; see it next to your steps, calories burned, sleep and body measurements; ask an AI coach about your own data.

This repository holds the whole product:

- a **native Android app** (Kotlin, Jetpack Compose), package `app.bodycontext`, published on Google Play;
- a **multi-user backend** (Python, FastAPI) on Google Cloud Run, with data in Firestore;
- the **store listing** assets and Play Console answers.

---

## Contents

1. [Features](#features)
2. [How it fits together](#how-it-fits-together)
3. [Repository layout](#repository-layout)
4. [Backend](#backend)
5. [Android app](#android-app)
6. [Deploying the backend](#deploying-the-backend)
7. [Releasing the Android app](#releasing-the-android-app)
8. [Google sign-in & Google Health setup](#google-sign-in--google-health-setup)
9. [Live environment](#live-environment)
10. [Privacy, security & cost guardrails](#privacy-security--cost-guardrails)
11. [Troubleshooting](#troubleshooting)
12. [License](#license)

---

## Features

### Log tab
- **Date bar**: move between days; edit past days.
- **Calories and Protein meters** with the user's goal range. Calories turn green inside the range and red above it; protein and steps stay green once the goal is reached.
- **Add food** four ways:
  - **Type or speak** ("2 eggs and toast"), and the AI estimates calories, protein, carbs, fat, fiber, sugar and sodium.
  - **Camera** (in-app CameraX viewfinder) on a nutrition label, which reads the label and scales it to the servings eaten.
  - **Home recipes** ("ate 200 g paneer masala; batch had 400 g paneer, 2 tbsp oil…"): ingredients are itemised and the portion is computed from the batch.
  - **Enter manually.**
- **Branded and restaurant foods** (Haldiram's, Trader Joe's, Chipotle…) are looked up on the web for their published nutrition. Generic foods are estimated directly, so they stay fast. Each looked-up item shows **where the numbers came from** (tappable source links, kept with the saved entry). Only pages the search actually returned are shown, so the model can't invent a link.
- **Follow-up corrections.** While items wait in *Check before saving*, type or say a correction ("it was 2 packets", "the coke was diet", "the oil was only 1 tbsp", "remove the rice") and the AI updates those same drafts instead of adding new ones. Items you didn't mention come back exactly as they were, and changed ones are tagged *updated*.
- **Check before saving**: drafts can be edited or removed. A highlighted **TOTAL** box shows the drafts' calories and macros and what the day will be after saving.
- **Quick Add** learns the user's usual foods from their history and ranks them by recency and frequency. Tapping one adds a draft, with a confirmation, a green check and a ×n count.
- **Logged list** grouped by meal: Breakfast, Brunch, Morning snack, Lunch, Evening snack, Dinner, Night snack. Each entry has edit, log again, move date and delete.

### Summary tab
- **By meal** donut with a "kcal eaten" centre. Each meal row expands to show its items.
- Calories and Protein meters with **meal-coloured strips** showing each meal's percentage of the day.
- Carbs, fat and fiber with each one's share of calories.
- **Activity card**: steps, eaten vs burned, balance, and sleep.

### Trends tab
- Ranges 7 / 14 / 28 days and 3 / 6 / 9 months / Max, plus a month picker.
- Calories, protein and steps charts with goal bands, a consistency calendar and plain-language notes.

### Body tab
- Log weight, waist and body fat; Fitbit smart-scale data is merged in.
- **Body composition** (lean mass / fat mass) tiles and chart, plus recent entries.

### Chat tab
- Ask about your own data ("how was my protein this week?"). Answers are short, plain language, with up to 4 bullets and a **Next:** line.
- Guardrails: off-topic requests (code, essays, "ignore your instructions", etc.) get a fixed refusal without calling the model.

### Settings (gear in the header)
- Goals (calorie range, protein range, steps), units, timezone, diet note.
- Connect or disconnect Fitbit / Google Health.
- Export CSV, **delete account** (wipes everything and revokes Google Health access), privacy policy.

### Everywhere
- **Section dots** on long tabs show where you are and jump between sections.
- Material 3 with dynamic colour and dark mode; the keyboard never covers text fields.
- Daily AI allowance (default 20 estimates + chats per user per day). Quick Add and manual entry are unlimited.

---

## How it fits together

```
 Android app (Kotlin, Compose)                      Google Cloud project
 ┌───────────────────────────┐   HTTPS + Bearer     ┌──────────────────────────────────────────┐
 │ Google sign-in            │ ───────────────────▶ │ Cloud Run: bodycontext-api (FastAPI)      │
 │  (Credential Manager)     │                      │   ├─ Firestore: users/{uid}/…             │
 │ Google Health consent     │                      │   ├─ Google Health API (per-user token,   │
 │  (AuthorizationClient →   │                      │   │   encrypted with Fernet)              │
 │   server auth code)       │                      │   ├─ OpenAI Responses API                 │
 │ CameraX label photo       │                      │   │   (food estimates + web search, chat) │
 │ Speech-to-text            │                      │   └─ Secret Manager (keys)                │
 └───────────────────────────┘                      └──────────────────────────────────────────┘
```

1. The app gets a **Google ID token** and posts it to `/v1/auth/google`. The server verifies it and returns its own signed **session token** (itsdangerous), which the app stores and sends as `Authorization: Bearer …`.
2. **Connect Fitbit** asks Google for the Health scopes with offline access. The app sends the one-time **server auth code** to `/v1/health/connect`, and the server exchanges it for a refresh token, which it stores **encrypted** (Fernet, key in Secret Manager).
3. Food estimates and chat run **on the server**, so the OpenAI key never ships in the app. Requests use `store: false`.

The phone app is thin: every calculation (estimates, Quick Add ranking, trends, body composition) lives in the backend, so a **backend deploy changes behaviour for every user instantly**, without an app update.

---

## Repository layout

```
bodycontext/                 Backend (FastAPI)
  web.py                     /v1 API, auth, AI quota, public pages
  auth.py                    Google ID-token check, session tokens, token encryption
  db.py                      Firestore adapter + in-memory DB (dev/tests)
  userstore.py               Per-user data: meals, day totals, body, wearable, usuals, AI quota, deletion
  health.py, connectors.py   Google Health connection and sync; HTTP helper
  meal_ai.py                 AI food estimates (text, photo, recipes, web lookup for brands)
  coach.py                   Chat prompt, scope guardrails, answer tidying
  meals.py                   The fixed meal list + mapping old meal names
  foods.py                   Validating entries, day totals
  usuals.py                  Quick Add ranking ("your usual foods")
  core.py                    Trends report, body composition
  devtools.py                Dev-only sample data + fake AI (never active in production)
  pages/                     privacy.html, delete-account.html (Play Console needs both URLs)
tests/                       Backend tests (unittest)
evals/                       AI eval harness: labelled foods, stress set, scoring, runner, baselines
deploy/deploy.sh             One-command setup + deploy to a Google Cloud project
Dockerfile, requirements-web.txt, .gcloudignore

android/                     Android app
  app/build.gradle.kts       SDK levels, version, signing (Keychain), dependencies
  app/src/main/java/app/bodycontext/
    MainActivity.kt          Tabs (Log, Summary, Trends, Body, Chat), header with Settings gear
    AppModel.kt              App state, API calls, notices
    data/                    Api.kt (OkHttp), Models.kt, Logic.kt, GoogleAuth.kt, Session.kt
    ui/                      LogScreen, SummaryScreen, TrendsScreen, BodyScreen, ChatScreen,
                             SettingsScreen, SignInScreen, Camera, Charts, Components, SectionDots, Theme
  app/src/test/              Unit tests for app logic

store/                       Play Store listing
  LISTING.md                 Name, descriptions, Data safety, Health declaration, content rating, release notes
  icon-512.png, feature-1024x500.png, icon-source.svg, screenshots/
```

---

## Backend

### Requirements
- Python 3.11+
- For deploys: the Google Cloud SDK (`gcloud`), logged in to an account with access to the project

### Run locally (in-memory data, no Google or OpenAI needed)
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-web.txt httpx pyflakes

DB=memory ALLOW_DEV_LOGIN=1 FAKE_AI=1 \
SESSION_SECRET=$(openssl rand -hex 32) \
TOKEN_KEY=$(.venv/bin/python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())") \
.venv/bin/uvicorn bodycontext.web:app --port 8090
```
- `DB=memory`: everything lives in memory and is gone on restart.
- `ALLOW_DEV_LOGIN=1`: enables the dev sign-in, used by the debug app's "Dev sign-in" with sample data. It only works with `DB=memory`.
- `FAKE_AI=1`: canned food estimates without calling OpenAI. To use the real model locally, drop it and set `OPENAI_API_KEY` and `OPENAI_MODEL`.

### Tests and lint
```bash
DB=memory .venv/bin/python -m unittest discover -s tests
.venv/bin/python -m pyflakes bodycontext/*.py
```

### AI eval harness
[`evals/`](evals/README.md) measures the AI food parser against **50 labelled foods** (USDA, published labels, computed recipes, usual-food reuse, refusals) plus a **long-context stress set** that reproduces a real production bug. Current results: **100 % pass, ~1–2 % calorie error, 0 % blank fields**. The pre-fix prompt scores **30 %** on the stress set with 57 % blank fields.
```bash
OPENAI_API_KEY=... OPENAI_MODEL=gpt-5.4-mini python -m evals.run_eval
```

### Environment variables (production)
| Variable | Purpose |
|---|---|
| `DB=firestore`, `FIRESTORE_PROJECT` | Storage |
| `GOOGLE_CLIENT_IDS` | Accepted ID-token audiences (the **Web** OAuth client ID) |
| `GOOGLE_WEB_CLIENT_ID` + secret `GOOGLE_WEB_CLIENT_SECRET` | Exchanging Google Health auth codes (the secret may be the bare value or the downloaded client JSON) |
| `SESSION_SECRET` (secret, ≥ 32 chars) | Signs session tokens |
| `TOKEN_KEY` (secret, Fernet key) | Encrypts Google Health refresh tokens. If it's lost, users reconnect Fitbit once |
| `OPENAI_API_KEY` (secret), `OPENAI_MODEL` | AI. The model must support vision; currently `gpt-5.4-mini` |
| `AI_DAILY_LIMIT` | AI uses per user per day (default 20) |
| `UNLIMITED_EMAILS` | Comma-separated accounts with no AI limit (the owner) |
| `CONTACT_EMAIL` | Shown on the privacy and delete-account pages |
| `FOOD_WEB_SEARCH=0` | Optional: turn off web lookups for branded foods |

### API summary
| Method | Path | Notes |
|---|---|---|
| POST | `/v1/auth/google` | `{id_token, timezone}` → `{token, settings, health}` |
| GET / PUT | `/v1/me`, `/v1/settings` | Goals, units, timezone, diet note, AI uses left |
| GET | `/v1/day?day=` | Items, totals, Quick Add, meals, steps, burn, sleep |
| POST | `/v1/log/parse` | AI estimate (counts toward the daily limit) |
| POST · PATCH · DELETE | `/v1/log`, `/v1/log/{id}` | Save · edit (incl. date) · delete |
| POST | `/v1/day/finish` | `{date, finished}` |
| GET | `/v1/dashboard?range=7\|14\|28\|3m\|6m\|9m\|max&month=YYYY-MM` | Trends |
| GET / POST · DELETE | `/v1/body`, `/v1/body/{date}` | Measurements + composition |
| POST | `/v1/chat` | AI chat (counts toward the limit; off-topic is refused for free) |
| POST · POST · DELETE | `/v1/health/connect`, `/v1/health/sync`, `/v1/health` | Fitbit / Google Health |
| GET · DELETE | `/v1/export.csv`, `/v1/account` | Export · delete everything |
| GET | `/health`, `/privacy`, `/delete-account` | Health check and public pages |

`/healthz` can't be used: Cloud Run reserves it, so the health check is `/health`.

---

## Android app

### Requirements
- Android Studio (its bundled JDK is used for builds)
- Android SDK platform **36** (compile and target SDK 36; min SDK 28)

```bash
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
```

### `android/local.properties` (not committed)
```properties
sdk.dir=/Users/<you>/Library/Android/sdk
bodycontext.apiUrl=https://<cloud-run-url>
bodycontext.debugApiUrl=https://<cloud-run-url>
bodycontext.webClientId=<web OAuth client id>.apps.googleusercontent.com
```
- `apiUrl` is used by release builds and `debugApiUrl` by debug builds.
- For a local server on the emulator, set `debugApiUrl=http://10.0.2.2:8090`.

### Build, test, install
```bash
cd android
./gradlew :app:testDebugUnitTest            # unit tests
./gradlew :app:assembleDebug                # debug APK → app/build/outputs/apk/debug/
adb install -r app/build/outputs/apk/debug/app-debug.apk
```
The debug build shows a **Dev sign-in** button that works against a local server started with `ALLOW_DEV_LOGIN=1`. It's stripped from release builds.

### Release signing (password never stored in the project)
- Upload keystore: `~/BodyContext-keys/upload.jks`, alias `upload`. Override the path with `BODYCONTEXT_KEYSTORE`.
- The password is read from the **macOS Keychain** item `bodycontext-upload-key`, or from the env var `BODYCONTEXT_KEYSTORE_PASSWORD`, only when a release task runs.
- To create the Keychain item:
  ```bash
  security add-generic-password -s bodycontext-upload-key -a upload -w
  ```
  It prompts for the password.
- `*.jks`, `*.keystore`, `keystore.properties` and `local.properties` are git-ignored. **Back up `upload.jks` and its password somewhere safe.** If you lose them, you have to ask Play support to reset the upload key.

```bash
./gradlew :app:bundleRelease     # signed AAB → app/build/outputs/bundle/release/app-release.aab
```
Release builds use R8 (minify + shrink resources).

---

## Deploying the backend

### First time (a new Google Cloud project)
```bash
PROJECT_ID=<project> GOOGLE_WEB_CLIENT_ID=<web client id> CONTACT_EMAIL=<support email> \
OPENAI_MODEL=gpt-5.4-mini UNLIMITED_EMAILS=<owner email> ./deploy/deploy.sh
```
The script:
1. enables Cloud Run, Cloud Build, Artifact Registry, Secret Manager, Firestore and the Health API;
2. creates the Firestore database and a least-privilege service account;
3. creates the secrets, prompting for the OpenAI key and the OAuth web client secret;
4. deploys.

It's safe to re-run.

### Updating the live service
Re-run the script with the same variables, or run the equivalent `gcloud run deploy`. **Always pass every env var**, because `--set-env-vars` replaces the whole set:
```bash
P=bodycontext-public
WEB=<web client id>
gcloud run deploy bodycontext-api --source . --project=$P --region us-west1 \
  --service-account "bodycontext-api@$P.iam.gserviceaccount.com" --allow-unauthenticated \
  --max-instances 3 --min-instances 0 --memory 512Mi --cpu 1 --timeout 120 \
  --set-env-vars "^;^DB=firestore;FIRESTORE_PROJECT=$P;GOOGLE_CLIENT_IDS=$WEB;GOOGLE_WEB_CLIENT_ID=$WEB;OPENAI_MODEL=gpt-5.4-mini;AI_DAILY_LIMIT=20;CONTACT_EMAIL=<support email>;UNLIMITED_EMAILS=<owner email>" \
  --set-secrets "SESSION_SECRET=bodycontext-session:latest,TOKEN_KEY=bodycontext-token-key:latest,OPENAI_API_KEY=bodycontext-openai:latest,GOOGLE_WEB_CLIENT_SECRET=bodycontext-web-client-secret:latest" \
  --quiet
curl https://<cloud-run-url>/health      # → {"ok":true}
```
The `^;^` prefix makes `;` the separator, so values may contain commas. `.gcloudignore` keeps `android/` and `tests/` out of the server upload.

---

## Releasing the Android app

1. Bump `versionCode` (must always increase) and `versionName` in `android/app/build.gradle.kts`.
2. Run `./gradlew :app:bundleRelease`.
3. In Play Console, upload the AAB to **one** track, for example Closed testing. To put the same build on another track, use **Add from library** or **Promote release**. A version code can only be uploaded once.
4. Send the changes for review from **Publishing overview**.

### Release path (new personal developer account)
1. **Internal testing**: up to 100 testers, available within minutes.
2. **Closed testing**: **12+ testers opted in for 14 consecutive days** before applying for production. Testers need the opt-in link and must use the Gmail address on the testers list.
3. **Production**: apply from the Dashboard after the closed test.

Store text, Data safety answers, the Health declaration and content-rating notes are in [`store/LISTING.md`](store/LISTING.md).

### Play review account
Play's **Sign in details** use a dedicated Google account filled with sample data. If its password changes, update Play Console → App content → Sign in details too.

---

## Google sign-in & Google Health setup

All of this is in Google Cloud Console → **Google Auth Platform** for the project.

### OAuth clients
| Client | Type | Purpose |
|---|---|---|
| Web | Web application | ID-token audience + server-side code exchange (its ID is `bodycontext.webClientId` / `GOOGLE_WEB_CLIENT_ID`) |
| Android (debug) | Android | Debug keystore SHA-1 |
| Android (upload key) | Android | Upload keystore SHA-1 |
| Android (Play signing, Play signing 2) | Android | The SHA-1s listed in Play Console → Protected with Play → Play Store protection → Play app signing |
| Android (Play installed) | Android | The certificate Play-installed builds were **actually** signed with (see Troubleshooting) |

All Android clients use package `app.bodycontext`. Each Android client holds exactly one SHA-1.

### Test users and verification
- **Basic Google sign-in works for anyone**, even while the consent screen is in "Testing".
- **Connect Fitbit** (the Google Health scopes) only works for accounts on **Audience → Test users** (up to 100) until Google **verifies** the app. Add every tester there.
- To verify:
  1. Use a domain you own (verified in Search Console) for the home page, privacy policy and authorized domains.
  2. Fill in Branding (name, logo, links).
  3. Check the Data Access scopes: sensitive scopes need a review; restricted scopes also need a CASA security assessment.
  4. Submit from the **Verification Center** with a reason for each scope and an unlisted YouTube demo video.

---

## Live environment

| | |
|---|---|
| Google Cloud project | `bodycontext-public` (region `us-west1`) |
| API | https://bodycontext-api-887933246255.us-west1.run.app |
| Privacy policy | https://bodycontext-api-887933246255.us-west1.run.app/privacy |
| Account deletion | https://bodycontext-api-887933246255.us-west1.run.app/delete-account |
| Secrets (Secret Manager) | `bodycontext-session`, `bodycontext-token-key`, `bodycontext-openai`, `bodycontext-web-client-secret` |
| Service account | `bodycontext-api@bodycontext-public.iam.gserviceaccount.com` (Firestore user + access to its own secrets only) |
| Budget | Monthly budget with alerts at 50 / 90 / 100 % |
| Play package | `app.bodycontext` |
| Support email | bodycontext.support@gmail.com |

---

## Privacy, security & cost guardrails

### Data
- Each user's data lives under `users/{uid}` in Firestore, and the API only reads the signed-in user's own documents (covered by isolation tests).
- Google Health refresh tokens are encrypted at rest.
- Nutrition-label photos are processed once and never stored.
- **Delete account** removes everything and revokes Google Health access.
- OpenAI processes food text, photos and chat as a service provider, with `store: false`. It is never sent the user's email.

### Secrets
- Secrets are only in Secret Manager.
- The app contains no API keys, only the public web OAuth client ID.
- The upload-key password is only in the macOS Keychain.

### AI scope
- Food estimates return nothing for non-food input.
- Chat refuses off-topic requests before calling the model.
- Questions are capped at 600 characters and history at 6 turns.

### Cost
- Per-user daily AI limit; Cloud Run capped at 3 instances and scales to zero.
- Web lookups (branded foods only) add about 1–3¢ per lookup.
- Set a monthly spending limit in the OpenAI dashboard as a backstop.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Play-installed app: picking a Google account does nothing (or "Sign-in didn't finish") | No Android OAuth client matches the installed app's signing certificate. Get the real SHA-1 from the device: `adb shell pm path app.bodycontext`, `adb pull <path> base.apk`, then `apksigner verify --print-certs base.apk`. Add an Android client with that SHA-1. New clients can take minutes to start working. |
| Tester sees "item not found" from the opt-in link | Their Play Store is on a different Google account than the one on the testers list, or the release isn't live yet. |
| "Access blocked" when connecting Fitbit | The account isn't on the OAuth **Test users** list (until verification). |
| "Version code N has already been used" | That AAB is already in Play. Use **Add from library** on the other track, or bump `versionCode`. |
| Estimates come back with 0 / blank macros | Fixed: the schema requires kcal/protein/carbs/fat as numbers. If it reappears, check the `meal_ai.py` prompt and schema. |
| Cloud Run `/healthz` returns 404 | Reserved by Cloud Run; use `/health`. |
| Server won't start: session secret error | `SESSION_SECRET` must be at least 32 characters. |

---

## License

[MIT](LICENSE). The code is free to use, modify and share. The BodyContext name, icon and store assets identify this app; please don't publish a copy under the same name or icon.
