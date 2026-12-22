#!/usr/bin/env bash
# Deploy BodyContext to Google Cloud Run. Safe to re-run: later runs just update the app.
# Usage: PROJECT_ID=my-project ALLOWED_EMAILS=me@gmail.com OPENAI_MODEL=<model-id> ./deploy/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

: "${PROJECT_ID:?Set PROJECT_ID (your Google Cloud project, the one with the Health + Sheets APIs)}"
: "${ALLOWED_EMAILS:?Set ALLOWED_EMAILS (Google account(s) allowed to sign in, comma-separated)}"
: "${OPENAI_MODEL:?Set OPENAI_MODEL (a vision-capable OpenAI model id)}"
REGION="${REGION:-us-west1}"          # us-west1/us-central1/us-east1 keep Cloud Storage in the free tier
SERVICE="${SERVICE:-bodycontext}"
BUCKET="${BUCKET:-${PROJECT_ID}-bodycontext-state}"
SA="bodycontext-run@${PROJECT_ID}.iam.gserviceaccount.com"

[ -f config.json ] || { echo "config.json missing (copy config.example.json and fill it in)"; exit 1; }
[ -f private/google_oauth_client.json ] || { echo "private/google_oauth_client.json missing (download it from Google Cloud > Credentials)"; exit 1; }
grep -q YOUR_SPREADSHEET_ID config.json && { echo "Put your real spreadsheet_id in config.json first"; exit 1; }

gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
BASE_URL="https://${SERVICE}-${PROJECT_NUMBER}.${REGION}.run.app"

echo "→ Enabling services"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com storage.googleapis.com --quiet

echo "→ Private bucket for the database and Google tokens"
gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1 || \
  gcloud storage buckets create "gs://$BUCKET" --location="$REGION" --uniform-bucket-level-access --public-access-prevention

echo "→ Service account the app runs as (only gets this bucket + its secrets)"
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create bodycontext-run --display-name="BodyContext app"
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$SA" --role=roles/storage.objectAdmin --quiet >/dev/null

put_secret() {  # name, file
  gcloud secrets describe "$1" >/dev/null 2>&1 || gcloud secrets create "$1" --replication-policy=automatic --quiet
  # Only add a new version when the content changed (Secret Manager's free tier covers 6 versions).
  if ! gcloud secrets versions access latest --secret="$1" 2>/dev/null | cmp -s - "$2"; then
    gcloud secrets versions add "$1" --data-file="$2" --quiet >/dev/null
    for old in $(gcloud secrets versions list "$1" --filter='state=ENABLED' --format='value(name)' --sort-by=~createTime | tail -n +2); do
      gcloud secrets versions destroy "$old" --secret="$1" --quiet >/dev/null
    done
  fi
  gcloud secrets add-iam-policy-binding "$1" --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor --quiet >/dev/null
}
echo "→ Secrets"
put_secret bodycontext-config config.json
put_secret bodycontext-oauth-client private/google_oauth_client.json
if ! gcloud secrets describe bodycontext-session >/dev/null 2>&1; then
  tmp=$(mktemp); python3 -c "import secrets;print(secrets.token_urlsafe(48),end='')" > "$tmp"; put_secret bodycontext-session "$tmp"; rm -f "$tmp"
fi
if ! gcloud secrets describe bodycontext-openai >/dev/null 2>&1; then
  read -rsp "OpenAI API key (input hidden): " KEY; echo
  tmp=$(mktemp); printf '%s' "$KEY" > "$tmp"; put_secret bodycontext-openai "$tmp"; rm -f "$tmp"; unset KEY
fi

echo "→ Building and deploying (first build takes a few minutes)"
gcloud run deploy "$SERVICE" --source . --region "$REGION" --service-account "$SA" \
  --allow-unauthenticated --max-instances 1 --min-instances 0 --memory 512Mi --cpu 1 --timeout 120 \
  --set-env-vars "BASE_URL=$BASE_URL,ALLOWED_EMAILS=$ALLOWED_EMAILS,OPENAI_MODEL=$OPENAI_MODEL,STATE_BUCKET=$BUCKET,BODYCONTEXT_CONFIG=/secrets/config/config.json,OAUTH_CLIENT_FILE=/secrets/oauth/client.json" \
  --set-secrets "/secrets/config/config.json=bodycontext-config:latest,/secrets/oauth/client.json=bodycontext-oauth-client:latest,SESSION_SECRET=bodycontext-session:latest,OPENAI_API_KEY=bodycontext-openai:latest" \
  --quiet

echo
echo "Done. App: $BASE_URL"
echo "Make sure this redirect URI is on your OAuth client (Google Cloud > APIs & Services > Credentials):"
echo "  $BASE_URL/oauth/callback"
