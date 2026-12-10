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

    database_url: str = "postgresql+psycopg://app:app@localhost:{{ cookiecutter.db_port }}/app"
    database_sync_url: str = "postgresql+psycopg://app:app@localhost:{{ cookiecutter.db_port }}/app"

    worker_id: str = "worker-local"
    worker_poll_interval: float = 2.0
    job_lease_seconds: int = 300
    job_max_attempts: int = 3
    # ── end core ──
{%- if cookiecutter.mail != "none" %}

    # ── mail ──
    # ── end mail ──
{%- endif %}
{%- if cookiecutter.auth == "password" %}

    # ── auth ──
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
