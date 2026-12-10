"""`Mailer` over SMTP (stdlib). Local: the Mailpit catcher (no auth, no TLS). Cloud: the
Google Workspace relay (smtp-relay.gmail.com:587, STARTTLS + app password)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.domain.errors import ConnectorError
from app.domain.mail import MailMessage


class SmtpMailer:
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
    ) -> None:
        self._host, self._port, self._sender = host, port, sender
        self._user, self._password = user, password
        self._starttls, self._timeout = starttls, timeout

    def connect(self) -> smtplib.SMTP:
        """Open a session with TLS and login applied (also used by check.py)."""
        client = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        try:
            if self._starttls:
                client.starttls()
            if self._user and self._password:
                client.login(self._user, self._password)
        except BaseException:
            client.close()
            raise
        return client

    def send(self, message: MailMessage) -> None:
        mime = build_mime(message, self._sender)
        try:
            with self.connect() as client:
                client.send_message(mime)  # To + Cc headers become the envelope recipients
        except (smtplib.SMTPException, OSError) as exc:
            raise ConnectorError(f"SMTP: could not send to {', '.join(message.to)}: {exc}") from exc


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
