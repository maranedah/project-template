"""Set-password notifiers (password reset and account invitation).

The Protocol (app.domain.auth.PasswordResetNotifier) hands the notifier only `(user_id,
purpose)`. A notifier that delivers a link calls `issuer(user_id, purpose)` -- bound to
`AuthService.issue_set_password_link` with `attach()` -- at SEND time: a retried mail mints a
fresh link and no secret sits in an outbox.

The mail layer's notifier (wired by the composition root) resolves the user, calls `issuer`
and mails the link. Until then the logging one is the default: it logs the link in `local`
env only, so a token never reaches production logs.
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


class _Attachable:
    _issuer: LinkIssuer | None = None

    def attach(self, issuer: LinkIssuer) -> None:
        """Bind the callback (AuthService.issue_set_password_link) after both are built."""
        self._issuer = issuer

    def _issue(self, user_id: int, purpose: SetPasswordPurpose) -> str:
        if self._issuer is None:
            raise RuntimeError("notifier not attached to the auth service")
        return self._issuer(user_id, purpose)


class InMemoryPasswordResetNotifier(_Attachable):
    """Records every message with the link minted at send time (tests)."""

    def __init__(self) -> None:
        self.sent: list[SentLink] = []

    def send(self, user_id: int, purpose: SetPasswordPurpose) -> None:
        self.sent.append(SentLink(user_id, purpose, self._issue(user_id, purpose)))


class LoggingPasswordResetNotifier(_Attachable):
    def __init__(self, *, show_link: bool) -> None:
        self._show_link = show_link

    def send(self, user_id: int, purpose: SetPasswordPurpose) -> None:
        if self._show_link:
            log.info("set-password link (%s) for user %d: %s", purpose.value, user_id, self._issue(user_id, purpose))
        else:
            log.warning("%s link requested for user %d but no mail layer is configured", purpose.value, user_id)
