"""Send every message to one capture mailbox (dev/test environments).

Wraps any `Mailer`. The original recipients are kept in the `X-Original-To` / `X-Original-Cc`
headers and in the subject suffix ` [para: <address>]`, which is how the e2e reader finds
the message a test provoked (each test uses its own unique address)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import replace

from app.domain.mail import Mailer, MailMessage

ORIGINAL_TO_HEADER = "X-Original-To"
ORIGINAL_CC_HEADER = "X-Original-Cc"


def subject_marker(address: str) -> str:
    return f"[para: {address}]"


class RedirectMailer:
    def __init__(self, inner: Mailer, target: str) -> None:
        self._inner, self._target = inner, target

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Forward the inner mailer's session batching (SMTP), if it has one."""
        inner_batch = getattr(self._inner, "batch", None)
        with inner_batch() if callable(inner_batch) else nullcontext():
            yield

    def send(self, message: MailMessage) -> None:
        original = ", ".join(message.to)
        headers = [*message.headers, (ORIGINAL_TO_HEADER, original)]
        if message.cc:
            headers.append((ORIGINAL_CC_HEADER, ", ".join(message.cc)))
        self._inner.send(
            replace(
                message,
                to=(self._target,),
                cc=(),
                subject=f"{message.subject} {subject_marker(original)}",
                headers=tuple(headers),
            )
        )
