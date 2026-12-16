"""Runtime settings. Mirrors .env.example — every APP_ var there is a field here.

One section per layer. Optional layers sit in cookiecutter `{% raw %}{% if %}{% endraw %}` blocks
so a project carries only the settings of the layers it was generated with.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_")

    # ── core ──
    env: str = "local"
    log_level: str = "INFO"
    timezone: str = "{{ cookiecutter.timezone }}"
    public_base_url: str = "http://localhost:{{ cookiecutter.frontend_port }}"
    # Bearer token for POST /tasks/periodic/{cadence} (Cloud Scheduler). Empty = endpoint off.
    tasks_token: str = ""
    # In-process scheduler thread for docker compose. Off in the cloud (Cloud Scheduler fires).
    scheduler_enabled: bool = False

    database_url: str = "postgresql+psycopg://app:app@localhost:{{ cookiecutter.db_port }}/app"
    database_sync_url: str = "postgresql+psycopg://app:app@localhost:{{ cookiecutter.db_port }}/app"

    worker_id: str = "worker-local"
    worker_poll_interval: float = 2.0
    job_lease_seconds: int = 300
    job_max_attempts: int = 3
    # ── end core ──
{%- if cookiecutter.mail != "none" %}

    # ── mail ──
    mail_backend: str = "{{ cookiecutter.mail }}"  # smtp | {% if cookiecutter.mail == "graph" %}graph | {% endif %}memory
    mail_from: str = "{{ cookiecutter.project_slug }} <noreply@localhost>"
    mail_redirect_to: str = ""  # dev/test: every message goes to this one capture mailbox
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""  # SECRET
    smtp_starttls: bool = False
{%- if cookiecutter.mail == "graph" %}
    graph_tenant_id: str = ""
    graph_client_id: str = ""
    graph_client_secret: str = ""  # SECRET
    graph_sender: str = ""  # mailbox the mail is sent from (UPN)
    graph_login_url: str = "https://login.microsoftonline.com"
    graph_api_url: str = "https://graph.microsoft.com/v1.0"
{%- endif %}
    # ── end mail ──
{%- endif %}
{%- if cookiecutter.auth == "password" %}

    # ── auth ──
    session_ttl_minutes: int = 480
    session_cookie_secure: bool = False  # True behind HTTPS (set in the deployed env)
    login_max_attempts: int = 5
    login_lock_minutes: int = 15
    # Signs the OIDC state cookie. Empty = random per process (fine locally; set it when
    # more than one instance serves the callback).
    auth_state_secret: str = ""
{%- if cookiecutter.use_entra == "yes" %}
    # Entra ID sign-in is off until entra_client_id is set.
    entra_tenant_id: str = ""
    entra_client_id: str = ""
    entra_client_secret: str = ""
    entra_authority: str = ""  # default: https://login.microsoftonline.com/<tenant>/v2.0

    @property
    def entra_authority_url(self) -> str:
        tenant = self.entra_tenant_id or "organizations"
        return self.entra_authority or f"https://login.microsoftonline.com/{tenant}/v2.0"
{%- endif %}
{%- if cookiecutter.use_google == "yes" %}
    # Google sign-in is off until google_client_id is set.
    google_client_id: str = ""
    google_client_secret: str = ""
    google_issuer: str = "https://accounts.google.com"
    # Comma-separated Google Workspace domains (the `hd` claim) allowed to sign in; empty = any.
    google_allowed_domains: str = ""

    @property
    def google_allowed_domain_list(self) -> list[str]:
        return [d.strip().lower() for d in self.google_allowed_domains.split(",") if d.strip()]
{%- endif %}
{%- if cookiecutter.use_claveunica == "yes" %}
    # ClaveÚnica sign-in is off until claveunica_client_id is set.
    claveunica_client_id: str = ""
    claveunica_client_secret: str = ""
    claveunica_issuer: str = "https://accounts.claveunica.gob.cl"
    claveunica_public_issuer: str = ""  # browser-facing base when it differs (local fake)
    claveunica_verify_id_token: bool = True
{%- endif %}
    # ── end auth ──
{%- endif %}
{%- if cookiecutter.use_storage == "yes" %}

    # ── storage ──
    # S3 API: MinIO locally, GCS through HMAC keys, or AWS S3 (docs/…/02-connectors.md).
    storage_endpoint: str = "http://localhost:{{ cookiecutter.storage_port }}"  # "" = AWS S3
    storage_bucket: str = "{{ cookiecutter.resource_prefix }}-files"
    storage_access_key: str = "minio"  # "" = boto3 default credential chain
    storage_secret_key: str = "minio-secret"  # SECRET
    storage_region: str = "us-east-1"
    # Host used to sign download URLs when browsers reach the store at another address than
    # the backend does (compose: minio:9000 inside, localhost:<port> outside). "" = endpoint.
    storage_public_endpoint: str = ""
    backup_prefix: str = "backups"
    # ── end storage ──
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}

    # ── signature ──
    # FirmaGob API v2 (docs/03-technical/01-project-organization/05-firmagob.md).
    firmagob_environment: str = "simulator"  # simulator | test | production
    firmagob_base_url: str = "http://localhost:{{ cookiecutter.signature_port }}/firma/v2"
    firmagob_api_token: str = "fake-key"  # SECRET (api_token_key)
    firmagob_secret: str = "fake-firmagob-secret"  # SECRET (HS256 key of the JWT)
    firmagob_entity: str = "Subsecretaría General de la Presidencia"
    firmagob_purpose_attended: str = "Propósito General"
    firmagob_purpose_unattended: str = "Desatendido"
    firmagob_test_run: str = ""  # published RUN that signs for anyone; never in production
    firmagob_timeout_seconds: float = 30.0
    # ── end signature ──
{%- endif %}


def load_settings() -> Settings:
    return Settings()
