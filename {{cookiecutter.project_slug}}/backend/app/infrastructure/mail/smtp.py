"""`Mailer` over SMTP (stdlib). Local: the Mailpit catcher (no auth, no TLS). Cloud: the
Google Workspace relay (smtp-relay.gmail.com:587, STARTTLS + app password)."""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from email.message import EmailMessage
from typing import TypeVar

from app.domain.errors import ConnectorError
from app.domain.mail import MailMessage

T = TypeVar("T")


class SmtpMailer:
    """One SMTP session per `batch()` (the outbox flush), else one per message.

    - Constructs `smtplib.SMTP(host, port)`: building it empty and calling `connect()` later
      leaves `_host` unset on CPython 3.12 and `starttls()` then fails.
    - STARTTLS always verifies the server certificate (`ssl.create_default_context()`); a bare
      `starttls()` does not, which hands the relay password to anyone in the middle.
    - Every failure becomes a ConnectorError naming the stage: connect, starttls, auth, send.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        sender: str,
        user: str = "",
        password: str = "",
        starttls: bool = False,
        timeout: float = 10.0,
        tls_context: ssl.SSLContext | None = None,
    ) -> None:
        self._host, self._port, self._sender = host, port, sender
        self._user, self._password = user, password
        self._starttls, self._timeout = starttls, timeout
        self._tls_context = tls_context
        self._session: smtplib.SMTP | None = None
        self._batching = False

    def _stage(self, stage: str, action: Callable[[], T]) -> T:
        try:
            return action()
        except Exception as exc:  # every failure leaves as the adapter's error
            raise ConnectorError(
                f"SMTP {stage} ({self._host}:{self._port}): {type(exc).__name__}: {exc}"
            ) from exc

    def connect(self) -> smtplib.SMTP:
        """Open a session with TLS and login applied (also used by check.py)."""
        client = self._stage(
            "connect", lambda: smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        )
        try:
            if self._starttls:
                context = self._tls_context or ssl.create_default_context()
                self._stage("starttls", lambda: client.starttls(context=context))
            if self._user and self._password:
                self._stage("auth", lambda: client.login(self._user, self._password))
        except BaseException:
            client.close()
            raise
        return client

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Reuse one session for every `send` inside the block (opened on first use)."""
        self._batching = True
        try:
            yield
        finally:
            self._batching = False
            if self._session is not None:
                session, self._session = self._session, None
                _close(session)

    def send(self, message: MailMessage) -> None:
        mime = build_mime(message, self._sender)
        if not self._batching:
            client = self.connect()
            try:
                self._stage("send", lambda: client.send_message(mime))
            finally:
                _close(client)
            return
        if self._session is None:
            self._session = self.connect()
        session = self._session
        try:
            session.send_message(mime)  # To + Cc headers become the envelope recipients
        except smtplib.SMTPServerDisconnected:
            # The relay closed an idle session: reconnect once, then it is a real failure.
            self._session = session = self.connect()
            self._stage("send", lambda: session.send_message(mime))
        except Exception as exc:
            raise ConnectorError(
                f"SMTP send ({self._host}:{self._port}): {type(exc).__name__}: {exc}"
            ) from exc


def _close(client: smtplib.SMTP) -> None:
    try:
        client.quit()
    except (smtplib.SMTPException, OSError):
        client.close()


def build_mime(message: MailMessage, sender: str) -> EmailMessage:
    mime = EmailMessage()
    mime["From"] = sender
    mime["To"] = ", ".join(message.to)
    if message.cc:
        mime["Cc"] = ", ".join(message.cc)
    mime["Subject"] = message.subject
    for name, value in message.headers:
        mime[name] = value
    mime.set_content(message.text)
    if message.html:
        mime.add_alternative(message.html, subtype="html")
    for att in message.attachments:
        maintype, _, subtype = att.media_type.partition("/")
        mime.add_attachment(
            att.content,
            maintype=maintype or "application",
            subtype=subtype or "octet-stream",
            filename=att.filename,
        )
    return mime
