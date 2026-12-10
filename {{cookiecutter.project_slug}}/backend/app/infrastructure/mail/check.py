"""verify_integrations check for mail: config sanity, SMTP login / Graph token, and with
`--send-to <address>` a real test message (through the redirect, when one is set)."""

from __future__ import annotations

import argparse
import smtplib

from app.domain.errors import ConnectorError, DomainError
from app.domain.mail import MailMessage
from app.infrastructure.connectors.report import Report
from app.infrastructure.mail.factory import BACKENDS, build_mailer
from app.infrastructure.mail.smtp import SmtpMailer
from app.settings import Settings

NAME = "mail"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--send-to", metavar="ADDRESS", help="mail: send a real test message")


def check(settings: Settings, report: Report, args: argparse.Namespace) -> None:
    backend = settings.mail_backend
    if backend not in BACKENDS:
        report.line("FAIL", NAME, f"APP_MAIL_BACKEND={backend!r}: expected one of {BACKENDS}")
        return
    if settings.mail_redirect_to:
        report.line("OK", NAME, f"every message is redirected to {settings.mail_redirect_to}")
    if backend == "memory":
        report.line("SKIPPED", NAME, "memory backend: nothing leaves the process")
        return
    if backend == "smtp" and not _check_smtp(settings, report):
        return
    if backend == "graph" and not _check_graph(settings, report):
        return
    if args.send_to:
        _send(settings, report, args.send_to)


def _check_smtp(settings: Settings, report: Report) -> bool:
    if not settings.mail_from:
        report.line("FAIL", NAME, "APP_MAIL_FROM is empty")
        return False
    mailer = SmtpMailer(
        host=settings.smtp_host,
        port=settings.smtp_port,
        sender=settings.mail_from,
        user=settings.smtp_user,
        password=settings.smtp_password,
        starttls=settings.smtp_starttls,
    )
    mode = (", STARTTLS" if settings.smtp_starttls else "") + (
        ", authenticated" if settings.smtp_user else ""
    )
    if settings.smtp_user and not settings.smtp_password:
        report.line("FAIL", NAME, "APP_SMTP_USER is set but APP_SMTP_PASSWORD is empty")
        return False
    try:
        with mailer.connect() as client:
            client.noop()
    except ConnectorError as exc:  # names the stage: connect, starttls or auth
        report.line("FAIL", NAME, str(exc))
        return False
    except (smtplib.SMTPException, OSError) as exc:
        report.line("FAIL", NAME, f"SMTP noop {settings.smtp_host}:{settings.smtp_port}: {exc}")
        return False
    report.line("OK", NAME, f"smtp {settings.smtp_host}:{settings.smtp_port}{mode}")
    return True
{%- if cookiecutter.mail == "graph" %}


def _check_graph(settings: Settings, report: Report) -> bool:
    from app.infrastructure.mail.factory import build_graph_client
    from app.infrastructure.mail.graph import token_roles

    missing = [
        n for n in ("graph_tenant_id", "graph_client_id", "graph_client_secret", "graph_sender")
        if not getattr(settings, n)
    ]  # fmt: skip
    if missing:
        report.line("FAIL", NAME, "missing " + ", ".join(f"APP_{n.upper()}" for n in missing))
        return False
    client = build_graph_client(settings)
    try:
        roles = token_roles(client.token.get())
    except DomainError as exc:
        report.line("FAIL", NAME, str(exc))
        return False
    finally:
        client.close()
    report.line("OK", NAME, f"graph application token; roles: {', '.join(sorted(roles)) or '-'}")
    if "Mail.Send" not in roles:
        report.line("WARN", NAME, "Mail.Send is not in the token (Exchange RBAC for Applications?)")
    return True
{%- else %}


def _check_graph(settings: Settings, report: Report) -> bool:
    report.line("FAIL", NAME, "graph backend is not part of this project (generated with mail=smtp)")
    return False
{%- endif %}


def _send(settings: Settings, report: Report, address: str) -> None:
    try:
        build_mailer(settings).send(
            MailMessage(
                to=(address,),
                subject="Prueba de correo",
                text=f"Mensaje de prueba ({settings.mail_backend}).",
            )
        )
    except DomainError as exc:
        report.line("FAIL", NAME, f"test message to {address}: {exc}")
        return
    report.line("OK", NAME, f"test message sent to {address} ({settings.mail_backend})")
