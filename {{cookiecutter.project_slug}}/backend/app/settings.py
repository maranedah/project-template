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
    # ── end mail ──
{%- endif %}
{%- if cookiecutter.auth == "password" %}

    # ── auth ──
    # ── end auth ──
{%- endif %}
{%- if cookiecutter.use_storage == "yes" %}

    # ── storage ──
    # ── end storage ──
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}

    # ── signature ──
    # ── end signature ──
{%- endif %}


def load_settings() -> Settings:
    return Settings()
