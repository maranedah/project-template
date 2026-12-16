# Non-secret settings of the dev environment. Secrets are Secret Manager references in
# backend/main.tf (docs/03-technical/08-security/01-secrets.md); never put a secret here.
config = {
  APP_TIMEZONE = "{{ cookiecutter.timezone }}"
{%- if cookiecutter.mail == "smtp" %}

  # Outgoing mail: SMTP relay. FILL host/user/from; the password is a secret.
  # Every outbound mail of dev goes to the redirect mailbox; empty in prod.
  APP_MAIL_BACKEND     = "smtp"
  APP_MAIL_FROM        = "FILL <noreply@example.com>"
  APP_MAIL_REDIRECT_TO = "FILL-test-mailbox@example.com"
  APP_SMTP_HOST        = "FILL-smtp-relay.example.com"
  APP_SMTP_PORT        = "587"
  APP_SMTP_USER        = "FILL"
  APP_SMTP_STARTTLS    = "true"
{%- elif cookiecutter.mail == "graph" %}

  # Outgoing mail: Microsoft Graph. FILL ids; the client secret is a secret.
  # Every outbound mail of dev goes to the redirect mailbox; empty in prod.
  APP_MAIL_BACKEND     = "graph"
  APP_MAIL_FROM        = "FILL <noreply@example.com>"
  APP_MAIL_REDIRECT_TO = "FILL-test-mailbox@example.com"
  APP_GRAPH_TENANT_ID  = "FILL"
  APP_GRAPH_CLIENT_ID  = "FILL"
  APP_GRAPH_SENDER     = "FILL"
{%- endif %}
{%- if cookiecutter.auth == "password" %}

  APP_SESSION_TTL_MINUTES   = "480"
  APP_SESSION_COOKIE_SECURE = "true"
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_entra == "yes" %}

  APP_ENTRA_TENANT_ID = "FILL"
  APP_ENTRA_CLIENT_ID = "FILL"
  APP_ENTRA_AUTHORITY = "https://login.microsoftonline.com/FILL/v2.0"
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_google == "yes" %}

  APP_GOOGLE_CLIENT_ID       = "FILL"
  APP_GOOGLE_ALLOWED_DOMAINS = ""
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_claveunica == "yes" %}

  APP_CLAVEUNICA_CLIENT_ID = "FILL"
  APP_CLAVEUNICA_ISSUER    = "https://accounts.claveunica.gob.cl"
{%- endif %}
{%- if cookiecutter.use_storage == "yes" %}

  # Files: GCS through the S3 API (HMAC key made by bootstrap). The bucket
  # (<project_id>-files) is set by backend/main.tf.
  APP_STORAGE_ENDPOINT = "https://storage.googleapis.com"
  APP_STORAGE_REGION   = "{{ cookiecutter.gcp_region }}"
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}

  # FirmaGob test environment.
  APP_FIRMAGOB_BASE_URL    = "https://api.firma.cert.digital.gob.cl/firma/v2"
  APP_FIRMAGOB_ENVIRONMENT = "test"
{%- endif %}
}

# Cloud Scheduler: cadence name => cron. Each calls POST /tasks/periodic/<name>; keep the
# names equal to the cadences the backend serves.
periodic_cadences = {
  "every-5-minutes" = "*/5 * * * *"
  "hourly"          = "0 * * * *"
  "daily"           = "0 6 * * *"
}
