#!/usr/bin/env bash
# Microsoft Graph mail (needs a Microsoft 365 tenant with Exchange Online licences).
# 1. Creates (or reuses) an app registration and a client secret with Azure CLI.
# 2. graph.ps1: shared mailboxes <slug>-noreply (sender) and <slug>-capture (dev capture),
#    and the app's Mail.Send + Mail.ReadWrite through Exchange RBAC for Applications scoped
#    to those two mailboxes only (a device-code sign-in as the admin is requested).
# 3. Drops any tenant-wide Entra grant of the mail roles.
# 4. Writes the keys to .env.graph (mode 600, git-ignored); optionally stores the secret
#    in Secret Manager (GRAPH_SECRET_PROJECT).
#   az login (tenant admin) && scripts/provision/graph.sh
# Env: GRAPH_APP_NAME (default "<project> mail"), GRAPH_ALIAS (mailbox prefix, default
# {{ cookiecutter.project_slug }}), MAIL_DOMAIN + DNS_PROJECT + DNS_ZONE (custom domain with
# DKIM in Cloud DNS), PWSH (path to pwsh), GRAPH_SECRET_PROJECT.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PWSH="${PWSH:-pwsh}"
NAME="${GRAPH_APP_NAME:-{{ cookiecutter.project_name }} mail}"
ALIAS="${GRAPH_ALIAS:-{{ cookiecutter.project_slug }}}"

TENANT="$(az account show --query tenantId -o tsv)"
DOMAIN="$(az rest --method GET --url 'https://graph.microsoft.com/v1.0/domains' \
  --query "value[?isInitial].id | [0]" -o tsv)"

APP_ID="$(az ad app list --display-name "$NAME" --query "[0].appId" -o tsv)"
if [ -z "$APP_ID" ]; then
  APP_ID="$(az ad app create --display-name "$NAME" --sign-in-audience AzureADMyOrg --query appId -o tsv)"
  az ad sp create --id "$APP_ID" >/dev/null
  echo "Created app registration $NAME ($APP_ID)."
fi
SP_ID="$(az ad sp show --id "$APP_ID" --query id -o tsv)"
# The secret is shown once and expires: note the date and rotate before it (max 2 years).
SECRET="$(az ad app credential reset --id "$APP_ID" --append --display-name mail --years 1 \
  --query password -o tsv)"

echo "Exchange sign-in: open the URL below and enter the code as a tenant admin."
"$PWSH" -NoProfile -File "$HERE/graph.ps1" -AppId "$APP_ID" -SpObjectId "$SP_ID" -Domain "$DOMAIN" \
  -Alias "$ALIAS" -DisplayName "$NAME" \
  -CustomDomain "${MAIL_DOMAIN:-}" -DnsProject "${DNS_PROJECT:-}" -DnsZone "${DNS_ZONE:-}"

# Scoped access is in place: drop any tenant-wide grant of the mail roles (a new tenant
# may have needed one temporarily while Exchange was still upgrading).
GRAPH_SP="$(az ad sp show --id 00000003-0000-0000-c000-000000000000 --query id -o tsv)"
for VALUE in Mail.Send Mail.ReadWrite; do
  ROLE="$(az ad sp show --id "$GRAPH_SP" --query "appRoles[?value=='$VALUE'].id | [0]" -o tsv)"
  for A in $(az rest --method GET \
      --url "https://graph.microsoft.com/v1.0/servicePrincipals/$SP_ID/appRoleAssignments" \
      --query "value[?appRoleId=='$ROLE'].id" -o tsv); do
    az rest --method DELETE \
      --url "https://graph.microsoft.com/v1.0/servicePrincipals/$SP_ID/appRoleAssignments/$A" >/dev/null
    echo "Removed tenant-wide Entra grant: $VALUE"
  done
  az ad app permission delete --id "$APP_ID" --api 00000003-0000-0000-c000-000000000000 \
    --api-permissions "$ROLE" >/dev/null 2>&1 || true
done

HOST="${MAIL_DOMAIN:-$DOMAIN}"
OUT="$ROOT/.env.graph"
umask 077
{
  echo "APP_MAIL_BACKEND=graph"
  echo "APP_GRAPH_TENANT_ID=$TENANT"
  echo "APP_GRAPH_CLIENT_ID=$APP_ID"
  echo "APP_GRAPH_CLIENT_SECRET=$SECRET"
  echo "APP_GRAPH_SENDER=${ALIAS}-noreply@$DOMAIN"
  echo "E2E_MAIL_MAILBOX=${ALIAS}-capture@$DOMAIN"
} > "$OUT"
chmod 600 "$OUT"
echo "Wrote $OUT (secret not shown). Sender ${ALIAS}-noreply@$HOST, capture mailbox ${ALIAS}-capture@$HOST."
echo "Dev capture: APP_MAIL_REDIRECT_TO=${ALIAS}-capture@$DOMAIN (a mailbox outside the tenant gives ErrorInvalidUser)."

if [ -n "${GRAPH_SECRET_PROJECT:-}" ]; then
  SM="{{ cookiecutter.resource_prefix }}-graph-client-secret"
  gcloud secrets describe "$SM" --project "$GRAPH_SECRET_PROJECT" >/dev/null 2>&1 \
    || gcloud secrets create "$SM" --replication-policy=automatic --project "$GRAPH_SECRET_PROJECT"
  printf '%s' "$SECRET" | gcloud secrets versions add "$SM" --data-file=- \
    --project "$GRAPH_SECRET_PROJECT" >/dev/null
  echo "Secret Manager: new version of $SM in $GRAPH_SECRET_PROJECT."
fi
echo "Check: docker compose exec backend python -m app.verify_integrations mail --send-to you@domain"
