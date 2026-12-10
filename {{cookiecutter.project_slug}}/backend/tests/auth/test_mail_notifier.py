"""Set-password links by mail: minted at enqueue, outbox body redacted once sent."""

import unittest

from app.application.mail import MailService
from app.domain.audit import Actor
from app.domain.mail import REDACTED_BODY
from app.infrastructure.auth.mail_notifier import MailPasswordResetNotifier
from app.infrastructure.mail.memory import InMemoryMailer
from app.infrastructure.mail.outbox import InMemoryMailOutbox
from tests.auth.support import make_harness


class MailNotifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mailer = InMemoryMailer()
        self.outbox = InMemoryMailOutbox()
        self.mail = MailService(self.mailer, self.outbox)
        self.h = make_harness(
            notifier_factory=lambda users: MailPasswordResetNotifier(users, self.mail, app_name="Demo")
        )
        self.h.add_user("ana@example.com")

    def test_reset_mail_carries_a_link_that_works_and_is_redacted_after_sending(self) -> None:
        self.h.auth.request_password_reset("ana@example.com")
        entry = self.outbox.get(1)
        assert entry is not None
        self.assertTrue(entry.sensitive)
        token = entry.message.text.split("reset_token=")[1].split()[0]
        self.mail.flush()
        self.assertIn("reset_token=", self.mailer.sent[0].text)
        self.assertEqual(entry.message.text, REDACTED_BODY)
        self.h.auth.set_password(token, "brand-new-password")
        self.assertTrue(self.h.auth.login("ana@example.com", "brand-new-password").token)

    def test_invite_mails_and_returns_no_link(self) -> None:
        user = self.h.auth.create_user(email="new@example.com", name="New", actor=Actor("1", "A"))
        self.assertIsNone(self.h.auth.send_invite(user.id or 0, Actor("1", "A")))
        self.assertEqual(self.outbox.get(1).message.to, ("new@example.com",))  # type: ignore[union-attr]
        self.assertIn("Invitación a Demo", self.outbox.get(1).message.subject)  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()
