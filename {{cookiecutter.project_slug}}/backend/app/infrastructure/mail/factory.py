"""Build the configured `Mailer` (APP_MAIL_BACKEND) and wrap it in the redirect when
APP_MAIL_REDIRECT_TO is set."""

from __future__ import annotations

from app.domain.errors import ConnectorError
from app.domain.mail import Mailer
{%- if cookiecutter.mail == "graph" %}
from app.infrastructure.mail.graph import GraphClient, GraphMailer, GraphToken
{%- endif %}
from app.infrastructure.mail.memory import InMemoryMailer
from app.infrastructure.mail.redirect import RedirectMailer
from app.infrastructure.mail.smtp import SmtpMailer
from app.settings import Settings

BACKENDS = ("smtp", {% if cookiecutter.mail == "graph" %}"graph", {% endif %}"memory")

{%- if cookiecutter.mail == "graph" %}


def build_graph_client(settings: Settings) -> GraphClient:
    token = GraphToken(
        login_url=settings.graph_login_url,
        tenant=settings.graph_tenant_id,
        client_id=settings.graph_client_id,
        client_secret=settings.graph_client_secret,
    )
    return GraphClient(api_url=settings.graph_api_url, token=token)
{%- endif %}


def build_mailer(settings: Settings) -> Mailer:
    backend = settings.mail_backend
    mailer: Mailer
    if backend == "smtp":
        mailer = SmtpMailer(
            host=settings.smtp_host,
            port=settings.smtp_port,
            sender=settings.mail_from,
            user=settings.smtp_user,
            password=settings.smtp_password,
            starttls=settings.smtp_starttls,
        )
{%- if cookiecutter.mail == "graph" %}
    elif backend == "graph":
        mailer = GraphMailer(build_graph_client(settings), sender=settings.graph_sender)
{%- endif %}
    elif backend == "memory":
        mailer = InMemoryMailer()
    else:
        raise ConnectorError(f"APP_MAIL_BACKEND={backend!r}: expected one of {', '.join(BACKENDS)}")
    if settings.mail_redirect_to:
        mailer = RedirectMailer(mailer, settings.mail_redirect_to)
    return mailer
