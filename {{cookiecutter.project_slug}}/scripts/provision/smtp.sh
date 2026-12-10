#!/usr/bin/env bash
# Outgoing mail through the Google Workspace SMTP relay (smtp-relay.gmail.com:587).
# Prompts for the relay account's app password (not echoed) and writes .env.smtp
# (mode 600, git-ignored). Merge its keys into .env (local) or push the password to Secret
# Manager (cloud, SMTP_SECRET_PROJECT). Prerequisites (Google Admin console, see
# docs/03-technical/01-project-organization/04-mail-and-sign-in.md): SMTP relay service on,
# "Require SMTP Authentication" and "Require TLS encryption"; 2-step verification and an app
# password for the relay account. Usage:
#   SMTP_USER=account@domain SMTP_FROM="{{ cookiecutter.project_name }} <noreply@domain>" \
#     [SMTP_SECRET_PROJECT=<gcp-project>] scripts/provision/smtp.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

: "${SMTP_USER:?set SMTP_USER to the Workspace account that authenticates}"
: "${SMTP_FROM:?set SMTP_FROM, e.g. \"{{ cookiecutter.project_name }} <noreply@your-domain>\"}"
read -r -s -p "App password for $SMTP_USER (not shown): " SMTP_PASSWORD
echo
[ -n "$SMTP_PASSWORD" ] || { echo "empty password" >&2; exit 1; }
# App passwords are shown in groups of four with spaces; SMTP takes them without.
SMTP_PASSWORD="${SMTP_PASSWORD// /}"

OUT="$ROOT/.env.smtp"
umask 077
{
  echo "APP_MAIL_BACKEND=smtp"
  echo "APP_SMTP_HOST=${SMTP_HOST:-smtp-relay.gmail.com}"
  echo "APP_SMTP_PORT=${SMTP_PORT:-587}"
  printf 'APP_MAIL_FROM="%s"\n' "$SMTP_FROM"
  echo "APP_SMTP_STARTTLS=true"
  echo "APP_SMTP_USER=$SMTP_USER"
  echo "APP_SMTP_PASSWORD=$SMTP_PASSWORD"
} > "$OUT"
chmod 600 "$OUT"
echo "Wrote $OUT (values not shown). Merge it into .env, then:"
echo "  docker compose up -d --force-recreate backend"
echo "  docker compose exec backend python -m app.verify_integrations mail --send-to you@domain"

if [ -n "${SMTP_SECRET_PROJECT:-}" ]; then
  SECRET="${SMTP_SECRET_NAME:-{{ cookiecutter.resource_prefix }}-smtp-password}"
  gcloud secrets describe "$SECRET" --project "$SMTP_SECRET_PROJECT" >/dev/null 2>&1 \
    || gcloud secrets create "$SECRET" --replication-policy=automatic --project "$SMTP_SECRET_PROJECT"
  printf '%s' "$SMTP_PASSWORD" | gcloud secrets versions add "$SECRET" --data-file=- \
    --project "$SMTP_SECRET_PROJECT" >/dev/null
  echo "Secret Manager: new version of $SECRET in $SMTP_SECRET_PROJECT (disable the old one)."
fi
