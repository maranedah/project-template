"""Mail domain, redirect, outbox flush and SMTP/MIME building. Offline."""

import ssl
import unittest
from datetime import UTC, datetime, timedelta
from unittest import mock

from app.application.mail import MailService
from app.domain.errors import NotFoundError
from app.domain.mail import Attachment, MailMessage, OutboxStatus
from app.domain.models import ValidationError
from app.infrastructure.mail.memory import InMemoryMailer
from app.infrastructure.mail.outbox import (
    InMemoryMailOutbox,
    decode_message,
    encode_message,
)
from app.infrastructure.mail.redirect import RedirectMailer
from app.infrastructure.mail.smtp import SmtpMailer, build_mime


def message(**kw: object) -> MailMessage:
    base: dict[str, object] = {"to": ("ana@example.com",), "subject": "Hola", "text": "Cuerpo"}
    return MailMessage(**{**base, **kw})  # type: ignore[arg-type]


class MessageTests(unittest.TestCase):
    def test_requires_recipient_and_subject(self) -> None:
        with self.assertRaises(ValidationError):
            message(to=())
        with self.assertRaises(ValidationError):
            message(to=("not-an-address",))
        with self.assertRaises(ValidationError):
            message(subject="  ")

    def test_rejects_header_injection(self) -> None:
        with self.assertRaises(ValidationError):
            message(subject="Hola\nBcc: x@example.com")
        with self.assertRaises(ValidationError):
            message(headers=(("X-A", "b\r\nc"),))

    def test_json_roundtrip_keeps_everything(self) -> None:
        original = message(
            cc=("b@example.com",),
            html="<p>Hola</p>",
            headers=(("X-Id", "1"),),
            attachments=(Attachment("a.pdf", b"\x00\xff", "application/pdf"),),
        )
        self.assertEqual(decode_message(encode_message(original)), original)


class RedirectTests(unittest.TestCase):
    def test_everything_goes_to_the_capture_mailbox(self) -> None:
        inner = InMemoryMailer()
        RedirectMailer(inner, "capture@example.com").send(
            message(to=("a@example.com", "b@example.com"), cc=("c@example.com",))
        )
        (sent,) = inner.sent
        self.assertEqual(sent.to, ("capture@example.com",))
        self.assertEqual(sent.cc, ())
        self.assertTrue(sent.subject.endswith("[para: a@example.com, b@example.com]"))
        headers = dict(sent.headers)
        self.assertEqual(headers["X-Original-To"], "a@example.com, b@example.com")
        self.assertEqual(headers["X-Original-Cc"], "c@example.com")


class FlushTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mailer = InMemoryMailer()
        self.clock = datetime(2026, 1, 1, tzinfo=UTC)
        self.outbox = InMemoryMailOutbox(now=lambda: self.clock)
        self.service = MailService(self.mailer, self.outbox, max_attempts=3)

    def later(self, minutes: int = 30) -> None:
        """Move past any retry backoff."""
        self.clock += timedelta(minutes=minutes)

    def test_flush_sends_and_marks_sent(self) -> None:
        entry_id = self.service.enqueue(message())
        result = self.service.flush()
        self.assertEqual((result.sent, result.failed, result.exhausted), (1, 0, 0))
        self.assertEqual(self.outbox.get(entry_id).status, OutboxStatus.SENT)  # type: ignore[union-attr]
        self.assertEqual(self.service.flush().sent, 0)  # nothing is sent twice

    def test_sensitive_body_is_redacted_only_once_sent(self) -> None:
        secret = MailMessage(to=("a@example.com",), subject="Enlace", text="https://app/?reset_token=SECRET")
        entry_id = self.service.enqueue(secret, sensitive=True)
        stored = self.outbox.get(entry_id)
        assert stored is not None
        self.assertIn("SECRET", stored.message.text)  # still readable while it waits
        self.service.flush()
        self.assertEqual(self.mailer.sent[0].text, secret.text)  # the recipient got the real body
        self.assertNotIn("SECRET", stored.message.text)
        self.assertEqual(stored.message.subject, "Enlace")

    def test_failure_is_retried_then_exhausted(self) -> None:
        entry_id = self.service.enqueue(message())
        self.mailer.fail_next = 10
        self.assertEqual(self.service.flush().failed, 1)
        self.later()
        self.assertEqual(self.service.flush().failed, 1)
        self.later()
        self.assertEqual(self.service.flush().exhausted, 1)
        self.later()
        entry = self.outbox.get(entry_id)
        assert entry is not None
        self.assertEqual((entry.status, entry.attempts), (OutboxStatus.EXHAUSTED, 3))
        self.assertIn("simulated", entry.last_error or "")
        self.assertEqual(self.service.flush().sent, 0)  # exhausted only leaves by a manual retry

    def test_recovers_after_a_transient_failure(self) -> None:
        self.service.enqueue(message())
        self.mailer.fail_next = 1
        self.assertEqual(self.service.flush().failed, 1)
        self.later()
        self.assertEqual(self.service.flush().sent, 1)

    def test_failed_entry_waits_for_its_backoff(self) -> None:
        self.service.enqueue(message())
        self.mailer.fail_next = 1
        self.assertEqual(self.service.flush().failed, 1)
        self.clock += timedelta(seconds=30)
        self.assertEqual(self.service.flush().sent, 0)  # 60 s backoff not over yet
        self.clock += timedelta(seconds=31)
        self.assertEqual(self.service.flush().sent, 1)

    def test_one_failure_does_not_block_the_rest(self) -> None:
        self.service.enqueue(message(subject="uno"))
        self.service.enqueue(message(subject="dos"))
        self.mailer.fail_next = 1
        result = self.service.flush()
        self.assertEqual((result.sent, result.failed), (1, 1))
        self.assertEqual([m.subject for m in self.mailer.sent], ["dos"])

    def test_non_domain_error_releases_the_entry(self) -> None:
        """A bug or bad address raising a plain exception must not leave the entry leased."""

        class Broken(InMemoryMailer):
            def send(self, message: MailMessage) -> None:
                raise ValueError("bad address")

        service = MailService(Broken(), self.outbox, max_attempts=3)
        entry_id = service.enqueue(message())
        self.assertEqual(service.flush().failed, 1)
        entry = self.outbox.get(entry_id)
        assert entry is not None
        self.assertEqual(entry.status, OutboxStatus.FAILED)
        self.assertIn("ValueError", entry.last_error or "")

    def test_manual_retry_of_exhausted(self) -> None:
        entry_id = self.service.enqueue(message())
        self.mailer.fail_next = 3
        for _ in range(3):
            self.service.flush()
            self.later()
        self.service.retry(entry_id)
        self.assertEqual(self.service.flush().sent, 1)
        with self.assertRaises(NotFoundError):
            self.service.retry(999)


class SmtpTests(unittest.TestCase):
    def test_mime_has_alternative_cc_and_attachment(self) -> None:
        mime = build_mime(
            message(cc=("b@example.com",), html="<p>x</p>",
                    attachments=(Attachment("a.txt", b"hi", "text/plain"),)),
            "App <noreply@example.com>",
        )  # fmt: skip
        self.assertEqual(mime["Cc"], "b@example.com")
        kinds = [p.get_content_type() for p in mime.walk()]
        self.assertIn("text/html", kinds)
        self.assertIn("text/plain", kinds)
        self.assertEqual([p.get_filename() for p in mime.iter_attachments()], ["a.txt"])

    def test_send_uses_starttls_and_login(self) -> None:
        with mock.patch("smtplib.SMTP") as smtp:
            SmtpMailer(
                host="h", port=587, sender="n@example.com", user="u", password="p", starttls=True
            ).send(message())
        client = smtp.return_value
        smtp.assert_called_once_with("h", 587, timeout=10.0)  # host at construction (3.12 STARTTLS)
        self.assertIsInstance(client.starttls.call_args.kwargs["context"], ssl.SSLContext)
        client.login.assert_called_once_with("u", "p")
        client.send_message.assert_called_once()
        client.quit.assert_called_once()

    def test_failure_becomes_connector_error(self) -> None:
        from app.domain.errors import ConnectorError

        with (
            mock.patch("smtplib.SMTP", side_effect=OSError("refused")),
            self.assertRaises(ConnectorError),
        ):
            SmtpMailer(host="h", port=1, sender="n@example.com").send(message())


if __name__ == "__main__":
    unittest.main()
