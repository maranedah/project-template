"""Integration check for OIDC sign-in: client configuration sane, discovery reachable.

Run with `make verify-integrations`. A provider whose client id is empty is SKIPPED (off).
Never prints a secret and never signs anybody in.
"""

from __future__ import annotations

import argparse
from urllib.parse import urlsplit

from app.domain.errors import ConnectorError
from app.infrastructure.connectors.http import HttpClient
from app.infrastructure.connectors.report import Report
from app.settings import Settings

NAME = "auth"


def _sane(label: str, report: Report, *, client_id: str, secret: str, base: str, redirect: str) -> bool:
    problems = []
    if not secret:
        problems.append("client secret empty")
    if urlsplit(base).scheme not in ("http", "https"):
        problems.append(f"issuer is not an http(s) URL: {base!r}")
    local = urlsplit(redirect).hostname in ("localhost", "127.0.0.1")
    if urlsplit(redirect).scheme != "https" and not local:
        problems.append("redirect URI must be https outside localhost")
    if problems:
        report.line("FAIL", NAME, f"{label}: " + "; ".join(problems))
        return False
    return True


def _reachable(label: str, report: Report, http: HttpClient, url: str, keys: tuple[str, ...]) -> None:
    try:
        doc = http.parse_json(http.get(url))
    except ConnectorError as exc:
        report.line("FAIL", NAME, f"{label}: discovery document unreachable ({exc})")
        return
    missing = [k for k in keys if k not in doc]
    if missing:
        report.line("FAIL", NAME, f"{label}: discovery document lacks {', '.join(missing)}")
    else:
        report.line("OK", NAME, f"{label}: discovery document reachable at {url}")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    return None


def check(settings: Settings, report: Report, args: argparse.Namespace) -> None:
    redirect = f"{settings.public_base_url.rstrip('/')}/api/auth/%s/callback"
    http = HttpClient(connector_name="auth check", max_attempts=1, timeout=5.0)
{%- if cookiecutter.use_entra == "yes" %}
    if not settings.entra_client_id:
        report.line("SKIPPED", NAME, "Entra ID: APP_ENTRA_CLIENT_ID is empty (provider off)")
    elif _sane(
        "Entra ID", report, client_id=settings.entra_client_id, secret=settings.entra_client_secret,
        base=settings.entra_authority_url, redirect=redirect % "entra",
    ):
        if not settings.entra_tenant_id:
            report.line("WARN", NAME, "Entra ID: APP_ENTRA_TENANT_ID empty, any tenant is accepted")
        _reachable(
            "Entra ID", report, http,
            f"{settings.entra_authority_url.rstrip('/')}/.well-known/openid-configuration",
            ("issuer", "authorization_endpoint", "token_endpoint", "jwks_uri"),
        )
{%- endif %}
{%- if cookiecutter.use_google == "yes" %}
    if not settings.google_client_id:
        report.line("SKIPPED", NAME, "Google: APP_GOOGLE_CLIENT_ID is empty (provider off)")
    elif _sane(
        "Google", report, client_id=settings.google_client_id,
        secret=settings.google_client_secret, base=settings.google_issuer,
        redirect=redirect % "google",
    ):
        if not settings.google_allowed_domain_list:
            report.line("WARN", NAME, "Google: APP_GOOGLE_ALLOWED_DOMAINS empty, any Google account may match a user")
        _reachable(
            "Google", report, http,
            f"{settings.google_issuer.rstrip('/')}/.well-known/openid-configuration",
            ("issuer", "authorization_endpoint", "token_endpoint", "jwks_uri"),
        )
{%- endif %}
{%- if cookiecutter.use_claveunica == "yes" %}
    if not settings.claveunica_client_id:
        report.line("SKIPPED", NAME, "ClaveÚnica: APP_CLAVEUNICA_CLIENT_ID is empty (provider off)")
    elif _sane(
        "ClaveÚnica", report, client_id=settings.claveunica_client_id,
        secret=settings.claveunica_client_secret, base=settings.claveunica_issuer,
        redirect=redirect % "claveunica",
    ):
        _reachable(
            "ClaveÚnica", report, http,
            f"{settings.claveunica_issuer.rstrip('/')}/openid/.well-known/openid-configuration",
            ("issuer", "jwks_uri"),
        )
{%- endif %}
    http.close()
