# Put BodyContext on your Android phone

The phone app is a web app hosted on **Google Cloud Run**. You open its link once in Chrome on your phone and tap **Install**, and it then behaves like a normal app with its own icon.

**Why Google Cloud:** your Google Cloud project already holds the Health + Sheets setup and the sign-in screen. Cloud Run gives a free HTTPS address and scales to zero when you're not using it. At 2–3 uses a day it stays inside the free tiers.

| Piece | What it does | Expected cost |
|---|---|---|
| Cloud Run (us-west1) | Runs the app only while you use it | $0 (free tier: 2M requests/month) |
| Cloud Storage bucket | Keeps the small database + Google sign-in tokens | $0 (5 GB free in us-west1) |
| Secret Manager | Holds config, OAuth client, OpenAI key | $0 (6 secret versions free) |
| Cloud Build + Artifact Registry | Builds the app when you deploy | $0–0.10 |
| OpenAI API | Food estimates from text/photos + chat | Usually under $1/month at this usage, depending on the model |

Set a **$5 budget alert** (Billing → Budgets & alerts) so you'd hear about any surprise.

## One-time setup (about 20 minutes)

### 1. Install the Google Cloud command-line tool on your Mac

```bash
brew install --cask google-cloud-sdk
gcloud auth login
```

### 2. Update your Google sign-in settings (Google Cloud console)

In **APIs & Services**, using the same project as before:

1. **OAuth consent screen → Data access (scopes):** add `openid`, `.../auth/userinfo.email`, and `.../auth/spreadsheets`. That last one is read + write, so the app can add food rows. Remove `spreadsheets.readonly`. Keep the Google Health activity (and sleep) scopes, and add `.../auth/googlehealth.health_metrics_and_measurements.readonly` (weight and body fat from a Fitbit scale; optional, so the box can be unticked at sign-in).
2. **Credentials → your Web OAuth client → Authorized redirect URIs:** add
   - `http://localhost:8080/oauth/callback` (for testing on your Mac)
   - `https://bodycontext-PROJECTNUMBER.us-west1.run.app/oauth/callback` (the deploy script prints the exact one)
3. Download the client JSON again if you don't have it, and save it as `private/google_oauth_client.json`.

### 3. Fill in `config.json`

It's already created, with your goal: recomposition, 140 g protein, 2,100–2,300 kcal, vegetarian. Replace `YOUR_SPREADSHEET_ID` with the ID from your sheet's URL (the part between `/d/` and `/edit`).

### 4. Deploy

```bash
PROJECT_ID=your-project-id \
ALLOWED_EMAILS=you@gmail.com \
OPENAI_MODEL=your-vision-capable-model-id \
./deploy/deploy.sh
```

It asks for your OpenAI API key once (hidden input) and stores it in Secret Manager. At the end it prints your app's address. To update the app later, run the same command again.

### 5. Install on your phone

1. Open the printed address in **Chrome on Android** and tap **Sign in with Google**.
2. Allow all the permissions. They're for Sheets plus Fitbit data, and only the email you listed in `ALLOWED_EMAILS` can get in.
3. In the Chrome menu (⋮), tap **Install app** (or **Add to Home screen**).

## Using it

- **Log tab:** type, tap 🎤 to speak, or tap 📷 to photograph a nutrition label or a plate. Then tap **Estimate nutrition**, fix anything that looks off, and tap **Save to sheet**. Nothing is written until you tap Save.
- **Finish day:** adds the blue separator row, the same convention your sheet already uses. When you log the first meal of a new day, the app offers to mark the previous day finished.
- **Trends:** calories against your range and Fitbit burn, protein against 140 g, weight, and steps.
- **Chat:** ask questions about your recent data. Tick the consent box first.

## Things to know

- **Weekly re-sign-in:** while your Google project's consent screen is in *Testing*, Google expires sign-ins after 7 days. The app then sends you back to Google sign-in automatically. It's one tap, about once a week. To stop this, open **OAuth consent screen → Audience** and click **Publish app** (*In production*). For your own account (under 100 users) Google doesn't need to review the app; you'll just see an "unverified app" screen at sign-in, where you choose *Advanced → Go to BodyContext*.
- **Body composition:** the Body tab takes an optional body fat % (from a gym scan or smart scale) and works out lean mass and fat mass. Your existing Body sheet tab gets a `body_fat_pct` column added automatically. If you later use a Fitbit Aria scale (or log body fat in the Fitbit app), its readings appear on their own after you tap *Allow Fitbit scale data* once. Your own entries always win over the scale's for the same day.
- **Extra nutrients:** fiber, sugar and sodium are estimated every time, but they're only saved if your sheet has those columns. To start tracking them, insert columns named `Fiber (g)`, `Sugar (g)` and `Sodium (mg)` right after `Fat (g)`. Use Sheets' *Insert column*, so your side summaries shift right instead of being overwritten. Then widen `nutrition_range` in `config.json`, for example `'Daily Log'!A3:L`, and redeploy.
- **ChatGPT logging still works:** keep using it if you want. Both write to the same sheet.

## Run it on your Mac (optional)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-web.txt
SESSION_SECRET=dev-$(date +%s)-change-me ALLOWED_EMAILS=you@gmail.com \
OPENAI_API_KEY=... OPENAI_MODEL=... \
.venv/bin/python -m uvicorn bodycontext.web:app --port 8080
```

Then open <http://localhost:8080>.

## Turning it off

```bash
gcloud run services delete bodycontext --region us-west1
```

Optionally also delete the bucket and the `bodycontext-*` secrets, and remove the app's access at <https://myaccount.google.com/permissions>.
