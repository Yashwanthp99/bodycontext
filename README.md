# BodyContext AI

A personal fitness data project that combines a Google Sheets food diary with Fitbit / Google Health activity data, body measurements, and a configurable goal. Python calculates the trends; an optional AI chat explains them using dated evidence.

**Status:** runnable local starter, with synthetic demo data. The meal-row parser has also been checked against a private read-only sheet snapshot. Your local Google OAuth client, Health API responses, and real model answers still need account-level validation. It is not a deployed service. See `UPGRADE.md` for the Daily Log update.

## Phone app (new)

A mobile web app you install on Android. Log food by typing, speaking or photographing a label. The AI drafts the nutrition values, you check them, and it writes the rows to your Daily Log sheet. It also shows today's protein and calorie progress, the trends, and the chat. It's hosted on Google Cloud Run, normally within the free tier. See **[DEPLOY.md](DEPLOY.md)**.

Note: the Sheets permission is now read + write (`auth/spreadsheets`) so the app can append rows. It only adds rows below your last entry and never edits existing ones.

## What it does

- Reads individual food entries from Google Sheets, groups them by date, and sums only Consumed items. A daily-summary input mode remains available.
- Reads Google Health v4 daily steps, estimated total calories, and optionally sleep sessions.
- Reads an optional body-measurements tab containing weight and waist measurements.
- Stores snapshots in SQLite; reimports replace old values instead of duplicating them.
- Calculates food averages on eligible closed days, matched-day energy balance, and changes between weekly mean weights.
- Provides a local Streamlit dashboard and an optional OpenAI Responses API chat with source references.
- Runs offline analytics and tests with Python's standard library. Google authorization and the UI use optional packages.

This is a single-user prototype. It has no public login or multi-user isolation. Run the dashboard on localhost.

## Try it without accounts

Use Python 3.11 or newer, unzip the project, and open a terminal inside `bodycontext-ai`:

```bash
python -m bodycontext demo
python -m unittest discover -s tests -v
```

The demo creates `data/demo.sqlite` and prints a 14-day report ending before 2026-09-24. All included measurements and the demo target are invented. They are not your health history.

To view the optional dashboard:

```bash
python -m venv .venv
# macOS / Linux:
source .venv/bin/activate
# Windows PowerShell instead:
# .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

Open the localhost URL printed by Streamlit. The synthetic dashboard works without an AI key. Requirements use compatible version ranges. `requirements-tested.txt` records the installed versions used for the included validation; use it for a reproducible Linux/Python 3.12 environment, or validate dependencies for your own platform.

## Architecture

```mermaid
flowchart TD
    A[Fitbit Air] --> B[Google Health API]
    C[ChatGPT food logging] --> D[Google Sheets]
    B --> E[Read-only Python sync]
    D --> E
    E --> F[SQLite daily records]
    G[Goal and body measurements] --> F
    F --> H[Python trend calculations]
    H --> I[Dashboard and evidence JSON]
    I --> J[Optional AI explanation]
```

Your current ChatGPT-to-Sheets logging stays the input workflow. The new app reads the resulting rows; it does not automatically inherit this ChatGPT conversation or its memory. Persistent goal settings live in `config.json`, and measurements live in SQLite. Chat history in the UI is session-only.

Start with structured retrieval from SQL. A vector database is unnecessary for adding daily calories or comparing weekly averages. Add document retrieval later if you introduce training notes or a curated reference collection.

## Connect your accounts

### 1. Create Google credentials

1. Create a Google Cloud project and enable **Google Health API** and **Google Sheets API**.
2. Configure the OAuth consent screen. For your own pilot, keep it in Testing and add the Google account used for your Fitbit/Google Health data as a test user. Add your Sheets account too if different.
3. Add the read-only scopes listed below. Create an OAuth client of type **Web application**.
4. Register **`http://localhost:8765/`** as an authorized redirect URI, including the trailing slash. This is the local callback used by the starter.
5. Download the client credentials JSON into `private/google_oauth_client.json`.
6. Copy `config.example.json` to `config.json`; set your current goal and spreadsheet settings.

Use the [official Google Health setup guide](https://developers.google.com/health/setup) for current console screens. Health scopes are restricted. Google's guide allows a test-user pilot and documents the verification/security review for public launch. Testing-mode refresh tokens expire after seven days; reconnect when needed.

Scopes requested by this starter:

| Connection | Scope | Purpose |
|---|---|---|
| Sheets | `https://www.googleapis.com/auth/spreadsheets.readonly` | Read the configured nutrition/body ranges |
| Health | `https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly` | Steps and total energy expenditure |
| Health, optional | `https://www.googleapis.com/auth/googlehealth.sleep.readonly` | Sleep duration |

The Sheets OAuth scope grants read access across spreadsheets the authorized account can access, although this code only requests the configured spreadsheet. The Health connection uses user OAuth, not a service account. Separate authorization commands allow different Google accounts for Sheets and Health. Set `health.sleep_enabled` to `false` before authorization if you do not want sleep access.

### 2. Map your nutrition sheet

Take the spreadsheet ID from between `/d/` and `/edit` in its URL. Put it in `sheets.spreadsheet_id`.

The default `nutrition_input: "meal_log"` reads **Daily Log** directly. Use `nutrition_range: "'Daily Log'!A3:I"` for the existing layout, where row 3 contains Date, Meal, Food, Quantity, Calories, Protein (g), Carbs (g), Fat (g), and Status. Reading from row 3 through column I excludes the side summaries. The range has no fixed ending row so newly appended entries are included.

The importer sums Consumed food rows by their date, using underlying numeric precision. Skipped, Planned, Pending, and Not Consumed entries are excluded. It treats a following blank/date-only blue separator as closing the preceding food block. The configured blue is `[74, 134, 232]` on the 0–255 RGB scale. A colored row containing food or nutrition values is never a separator. Every new consumed entry for a previously closed date reopens it until a following separator.

Past dates with a closing separator and available calories/protein are eligible for trends. Today and future dates stay open. Missing separators leave the date unconfirmed. Closure is **inferred**, not proof that every meal was logged; reports and AI context include that qualification. No Complete column or Daily Summaries update is required in meal-log mode. If the separator color/layout changes, update the configuration or parser before relying on its closure classification. The importer never changes your Sheet.

For an alternative daily-summary input, set `nutrition_input` to `daily_summary`, select one row per date, and map `date`, `kcal`, `protein_g`, optional `carbs_g`/`fat_g`, and `complete`:

| date | kcal | protein_g | carbs_g | fat_g | complete |
|---|---:|---:|---:|---:|---|
| 2026-09-20 | 2350 | 145 | 260 | 78 | TRUE |
| 2026-09-21 | 1100 | 62 | 130 | 35 | FALSE |

These are daily-summary schema examples only. Format dates as `YYYY-MM-DD`. Use grams for macros and kcal for food energy. In daily-summary mode, a complete day requires calories and protein. `complete=TRUE` means you have finished logging that day's food; leave it FALSE or blank until then. Meal-log mode also accepts native Google date serials and sums underlying numeric cell values.

Exclude totals and unrelated side-by-side tables from either input range. Duplicate daily dates are expected in meal-log mode and rejected in daily-summary mode. Invalid rows produce an error and preserve the prior snapshot. Empty input is treated as a configuration problem. Reimporting the table handles corrected and removed rows without duplicating prior imports. Identical food rows within a single sheet are counted separately because they can represent repeated servings.

For body trends, optionally prepare a `Body` tab:

| date | weight_kg | waist_cm |
|---|---:|---:|
| 2026-09-20 | 79.1 | 88.0 |
| 2026-09-21 | 79.0 | |

Set `body_range` to `'Body'!A:C`. Record measurements under consistent conditions; blank means unknown. The code does not infer weight, waist, or body-fat percentage from your band. Strength sets/reps/load are a future input, not something this version measures.

### 3. Authorize and sync

From the project directory, with dependencies installed:

```bash
python -m bodycontext authorize sheets
python -m bodycontext authorize health
python -m bodycontext sync-sheets
python -m bodycontext sync-health --days 28
python -m bodycontext report --days 28
```

Each authorization opens Google's consent screen in your browser. No password is entered into the app. Complete the flow on the same computer running the command. Tokens are saved in the ignored `private/` directory and refreshed on demand.

The health sync excludes today's unfinished day. Repeat both sync commands after your wearable has synced and your food log is updated. A 14-day rolling reimport picks up recent corrections; run a longer reimport after editing older records. A successful empty Health result clears only its requested local window and leaves missing values unknown. A failed request preserves previous local data. Freshness and data coverage are shown in reports.

The API aggregates civil calendar days using the provider's local-date semantics. Keep your sheet dates in the same local-day convention. The configured timezone determines 'today' and the sync cutoff; it does not reassign historical Google Health days. Review date alignment when traveling across timezones.

### 4. Enable AI chat

Create an OpenAI API key for this project and choose a Responses-compatible text model available to your API account. Set environment variables; do not put keys in source files.

macOS / Linux:

```bash
export OPENAI_API_KEY='YOUR_API_KEY'
export OPENAI_MODEL='YOUR_AVAILABLE_MODEL_ID'
```

Windows PowerShell:

```powershell
$env:OPENAI_API_KEY='YOUR_API_KEY'
$env:OPENAI_MODEL='YOUR_AVAILABLE_MODEL_ID'
```

Then use the dashboard's chat tab, or:

```bash
python -m bodycontext ask --days 28 --allow-sensitive "What do these trends say about my current goal?"
```

For live data, the checkbox / `--allow-sensitive` explicitly enables sending daily summaries, your configured goal, question, and recent chat turns to OpenAI. The app excludes spreadsheet identifiers and tokens from model context. It does not send your full food diary or raw heart-rate samples. Your question or free-text goal can still contain personal information.

`store: false` disables Responses application-state storage; it is **not** a guarantee of zero retention. Review [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data) for applicable logging and retention. API usage is separate from a ChatGPT subscription. No model call is made by the offline demo or report command.

## APIs used

| API | Request | Function |
|---|---|---|
| Google OAuth | Browser consent + token refresh | Authorize the user, keep tokens current |
| Google Sheets v4 | `GET /v4/spreadsheets/{id}` with a range and field mask | Read Daily Log values and separator fill colors |
| Google Sheets v4 | `GET /v4/spreadsheets/{id}/values/{range}` | Optional daily-summary mode and body measurements |
| Google Health v4 | `POST /v4/users/me/dataTypes/steps/dataPoints:dailyRollUp` | Daily reconciled steps |
| Google Health v4 | `POST /v4/users/me/dataTypes/total-calories/dataPoints:dailyRollUp` | Estimated total daily burn |
| Google Health v4 | `GET /v4/users/me/dataTypes/sleep/dataPoints` | Sleep sessions, filtered by local end date |
| OpenAI | `POST /v1/responses` | Explain the calculated evidence |

The Health rollup POST requests are read operations, not writes to your health record. Health queries are chunked into at most 14-day intervals, and list pagination is handled. Sleep uses the longest recorded session ending on each date, which avoids adding overlapping records but omits additional naps from its displayed duration.

## How the calculations work

`estimated daily balance = logged intake − wearable total daily burn`

Total burn already includes basal metabolism and activity. Adding gym calories again would double-count activity. The result is an estimate, not measured fat loss or gain. Device estimates, incomplete wear, and food-portion errors can all affect it.

- Food averages include explicitly complete days in daily-summary mode, or past days closed by a blue separator in meal-log mode. The latter are labeled inferred.
- Energy averages include only dates with both complete food logs and a total-burn observation. The intake and burn averages use the same dates.
- Missing data stays null; it is never filled with zero.
- Weekly weight change compares two seven-day means, with at least three measurements in each window. This is a product coverage rule, not a clinical standard.
- Fewer than seven paired energy days or an unavailable weight trend prompts the AI to ask for better data instead of adjusting calorie targets. This is a prompt instruction, not a guaranteed enforcement layer.
- The app makes no claim to identify muscle versus fat gain from body weight alone.

Set your current goal explicitly: muscle gain, fat loss, or recomposition. Set a protein target only if you have chosen one. All real-user targets default to null. No old target from another conversation is assumed.

## Make this a strong portfolio project

The engineering story is reliable personal context: two independently updated systems, daily reconciliation, correct denominators, explicit missingness, and inspectable AI evidence.

1. **MVP (included):** adapters, local storage, data validation, trends, optional dashboard/chat, and tests.
2. **Personal validation:** map your real sheet, compare a few API days against the Google Health app, and test with your chosen model. Track sync failures, answer latency, usage cost, and unsupported claims.
3. **Coaching depth:** add strength training records, declared training goals, period comparisons, adherence trends, and an evaluation set of questions with expected numerical answers.
4. **Service version:** add webhooks plus a queue, idempotent jobs, Postgres, encrypted token storage, authenticated users, account isolation, deletion/disconnect, and health-scope verification before public launch. Prefer webhooks for a production integration; this starter has manual sync only.

Possible questions: “How many complete days did I log?”, “How did my weekly mean weight change?”, “Am I meeting the protein target I set?”, or “What data is missing before changing my plan?”

After you validate and extend it, a truthful resume description could be: **Built a personal fitness analytics prototype integrating Google Health and Google Sheets through OAuth, with idempotent ingestion, data-quality checks, and evidence-grounded AI summaries.** Add measured performance/results only after measuring them. Do not present the starter as a production deployment or clinically validated coach.

## Project files

- `bodycontext/connectors.py`: OAuth, read-only API adapters, retries, pagination.
- `bodycontext/daily_log.py`: meal aggregation and inferred separator-based day closure.
- `bodycontext/core.py`: validation, SQLite snapshots, trend calculations.
- `bodycontext/coach.py`: minimized evidence and optional model call.
- `bodycontext/__main__.py`: terminal commands.
- `app.py`: optional local dashboard and session chat.
- `examples/`: synthetic data suitable for a public repository.
- `tests/test_pipeline.py`: deterministic and mocked integration checks.
- `tests/test_daily_log.py`: meal rows, status filtering, native dates, colored separators, and incomplete-day checks.
- `docs/SOURCES.md`: official sources and API design notes.
- `docs/VALIDATION.md`: what has and has not been tested.

Keep private data, credentials, generated databases, reports, and `config.json` out of GitHub. Local token files have restrictive Unix file permissions but are not application-encrypted; Windows users should use a private user directory with appropriate access controls. For a hosted service, use a proper encrypted secret store. Delete local data/tokens and revoke the app in your Google account when disconnecting. The prototype does not claim medical-device or healthcare-regulatory compliance.
