#!/usr/bin/env bash
# Deploy the BodyContext API (Play Store version) to its own Google Cloud project. Safe to re-run.
# Usage:
#   PROJECT_ID=bodycontext-public GOOGLE_WEB_CLIENT_ID=xxx.apps.googleusercontent.com \
#   CONTACT_EMAIL=support@yourdomain OPENAI_MODEL=<vision model id> ./deploy/deploy.sh
#   Optional: UNLIMITED_EMAILS=you@gmail.com (comma-separated accounts with no daily AI limit)
set -euo pipefail
cd "$(dirname "$0")/.."

: "${PROJECT_ID:?Set PROJECT_ID (a NEW project, not the one the personal app uses)}"
: "${GOOGLE_WEB_CLIENT_ID:?Set GOOGLE_WEB_CLIENT_ID (OAuth client of type Web application)}"
: "${CONTACT_EMAIL:?Set CONTACT_EMAIL (shown on the privacy and delete-account pages)}"
: "${OPENAI_MODEL:?Set OPENAI_MODEL (a vision-capable OpenAI model id)}"
REGION="${REGION:-us-west1}"
SERVICE="${SERVICE:-bodycontext-api}"
AI_DAILY_LIMIT="${AI_DAILY_LIMIT:-20}"
SA="bodycontext-api@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud config set project "$PROJECT_ID" >/dev/null
echo "→ Enabling services"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com firestore.googleapis.com health.googleapis.com --quiet

echo "→ Firestore database (native mode)"
gcloud firestore databases describe --database="(default)" >/dev/null 2>&1 || \
  gcloud firestore databases create --database="(default)" --location="$REGION" --type=firestore-native --quiet

echo "→ Service account (Firestore + its own secrets only)"
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create bodycontext-api --display-name="BodyContext API"
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA" --role=roles/datastore.user --quiet >/dev/null

random_value() { python3 -c 'import base64,os,sys;sys.stdout.write(base64.urlsafe_b64encode(os.urandom(32)).decode())'; }
ask_hidden() { local v; read -rsp "$1 (hidden): " v </dev/tty; echo >/dev/tty; printf %s "$v"; }
new_secret() {  # name, function that prints the value; never overwrites an existing secret
  if ! gcloud secrets describe "$1" >/dev/null 2>&1; then
    gcloud secrets create "$1" --replication-policy=automatic --quiet
    local tmp; tmp=$(mktemp); "${@:2}" > "$tmp"; gcloud secrets versions add "$1" --data-file="$tmp" --quiet >/dev/null; rm -f "$tmp"
  fi
  gcloud secrets add-iam-policy-binding "$1" --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor --quiet >/dev/null
}
echo "→ Secrets"
new_secret bodycontext-session random_value
# Fernet key (32 random bytes, url-safe base64) for Google Health refresh tokens.
# Losing it means every user reconnects Fitbit once; it never leaves Secret Manager.
new_secret bodycontext-token-key random_value
new_secret bodycontext-openai ask_hidden "OpenAI API key"
new_secret bodycontext-web-client-secret ask_hidden "OAuth web client secret"

echo "→ Building and deploying"
gcloud run deploy "$SERVICE" --source . --region "$REGION" --service-account "$SA" \
  --allow-unauthenticated --max-instances 3 --min-instances 0 --memory 512Mi --cpu 1 --timeout 120 \
  --set-env-vars "^;^DB=firestore;FIRESTORE_PROJECT=$PROJECT_ID;GOOGLE_CLIENT_IDS=$GOOGLE_WEB_CLIENT_ID;GOOGLE_WEB_CLIENT_ID=$GOOGLE_WEB_CLIENT_ID;CONTACT_EMAIL=$CONTACT_EMAIL;OPENAI_MODEL=$OPENAI_MODEL;AI_DAILY_LIMIT=$AI_DAILY_LIMIT;UNLIMITED_EMAILS=${UNLIMITED_EMAILS:-}" \
  --set-secrets "SESSION_SECRET=bodycontext-session:latest,TOKEN_KEY=bodycontext-token-key:latest,OPENAI_API_KEY=bodycontext-openai:latest,GOOGLE_WEB_CLIENT_SECRET=bodycontext-web-client-secret:latest" \
  --quiet

URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)')
echo
echo "Done. API: $URL"
echo "Privacy policy URL for Play Console:   $URL/privacy"
echo "Account deletion URL for Play Console: $URL/delete-account"
echo "Put the API URL in android/local.properties as bodycontext.apiUrl=$URL"
