"""Set-password notifiers (password reset and account invitation).

The Protocol (app.domain.auth.PasswordResetNotifier) hands the notifier only `(user_id,
purpose)`. A notifier that delivers a link calls `issuer(user_id, purpose)` -- bound to
`AuthService.issue_set_password_link` with `attach()`. Re-issuing invalidates earlier links.

Without a mail layer `ReturnLinkPasswordResetNotifier` hands the link back to the caller; with
one, `mail_notifier.MailPasswordResetNotifier` mails it (sensitive outbox entry).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from app.domain.identity import SetPasswordPurpose

log = logging.getLogger(__name__)

LinkIssuer = Callable[[int, SetPasswordPurpose], str]


@dataclass(frozen=True)
class SentLink:
    user_id: int
    purpose: SetPasswordPurpose
    link: str


class Attachable:
    _issuer: LinkIssuer | None = None

    def attach(self, issuer: LinkIssuer) -> None:
        """Bind the callback (AuthService.issue_set_password_link) after both are built."""
        self._issuer = issuer

    def _issue(self, user_id: int, purpose: SetPasswordPurpose) -> str:
        if self._issuer is None:
            raise RuntimeError("notifier not attached to the auth service")
        return self._issuer(user_id, purpose)


class InMemoryPasswordResetNotifier(Attachable):
    """Records every message with the link minted at send time; behaves as if it were mailed
    (returns None). Tests."""

    def __init__(self) -> None:
        self.sent: list[SentLink] = []

    def send(self, user_id: int, purpose: SetPasswordPurpose) -> str | None:
        self.sent.append(SentLink(user_id, purpose, self._issue(user_id, purpose)))
        return None


class ReturnLinkPasswordResetNotifier(Attachable):
    """No mail layer: nothing can be delivered, so the link goes back to the caller (the API
    shows it once to the administrator who invited the user). Public reset requests
    discard it. In `local` env the link is also logged."""

    def __init__(self, *, log_link: bool) -> None:
        self._log_link = log_link

    def send(self, user_id: int, purpose: SetPasswordPurpose) -> str | None:
        link = self._issue(user_id, purpose)
        if self._log_link:
            log.info("set-password link (%s) for user %d: %s", purpose.value, user_id, link)
        return link
