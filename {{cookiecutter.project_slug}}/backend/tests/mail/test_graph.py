"""Graph token cache, 401 refresh, 429 backoff and sendMail payload. Offline (MockTransport)."""

import json
import unittest

import httpx

from app.domain.errors import ConnectorError
from app.domain.mail import Attachment, MailMessage
from app.infrastructure.mail.graph import GraphClient, GraphMailer, GraphToken, token_roles


class Fake:
    """Scripted Graph: counts token requests, replays queued statuses for sendMail."""

    def __init__(self, send_statuses: list[tuple[int, dict[str, str]]] | None = None) -> None:
        self.tokens = 0
        self.sent: list[dict] = []
        self.statuses = list(send_statuses or [])

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            self.tokens += 1
            return httpx.Response(200, json={"access_token": f"t{self.tokens}", "expires_in": 3600})
        status, headers = self.statuses.pop(0) if self.statuses else (202, {})
        if status == 202:
            self.sent.append(json.loads(request.content))
        return httpx.Response(status, headers=headers, json={"error": {"code": "x", "message": "m"}})


def build(fake: Fake, sleeps: list[float] | None = None) -> tuple[GraphMailer, GraphClient]:
    transport = httpx.MockTransport(fake)
    token = GraphToken(login_url="https://login", tenant="t", client_id="c", client_secret="s",
                       transport=transport)  # fmt: skip
    client = GraphClient(api_url="https://graph/v1.0", token=token, transport=transport,
                         sleep=(sleeps if sleeps is not None else []).append)  # fmt: skip
    return GraphMailer(client, sender="noreply@example.com"), client


MSG = MailMessage(to=("a@example.com",), subject="Hola", text="Cuerpo", cc=("b@example.com",),
                  headers=(("X-Id", "1"),))  # fmt: skip


class GraphTests(unittest.TestCase):
    def test_send_payload_and_token_reuse(self) -> None:
        fake = Fake()
        mailer, _ = build(fake)
        mailer.send(MSG)
        mailer.send(MSG)
        self.assertEqual(fake.tokens, 1)
        message = fake.sent[0]["message"]
        self.assertEqual(message["toRecipients"][0]["emailAddress"]["address"], "a@example.com")
        self.assertEqual(message["ccRecipients"][0]["emailAddress"]["address"], "b@example.com")
        self.assertEqual(message["internetMessageHeaders"], [{"name": "X-Id", "value": "1"}])
        self.assertEqual(message["body"]["contentType"], "Text")

    def test_401_refreshes_the_token_once(self) -> None:
        fake = Fake([(401, {})])
        mailer, _ = build(fake)
        mailer.send(MSG)
        self.assertEqual(fake.tokens, 2)
        self.assertEqual(len(fake.sent), 1)

    def test_429_waits_retry_after_and_retries(self) -> None:
        sleeps: list[float] = []
        fake = Fake([(429, {"Retry-After": "5"}), (429, {"Retry-After": "1"})])
        mailer, _ = build(fake, sleeps)
        mailer.send(MSG)
        self.assertEqual(sleeps, [5.0, 1.0])
        self.assertEqual(len(fake.sent), 1)

    def test_persistent_429_is_an_error_not_a_silent_drop(self) -> None:
        fake = Fake([(429, {})] * 5)
        mailer, _ = build(fake, [])
        with self.assertRaises(ConnectorError):
            mailer.send(MSG)
        self.assertEqual(fake.sent, [])

    def test_oversized_attachments_are_refused(self) -> None:
        mailer, _ = build(Fake())
        big = MailMessage(to=("a@example.com",), subject="s", text="t",
                          attachments=(Attachment("a.bin", b"x" * (4 * 1024 * 1024)),))  # fmt: skip
        with self.assertRaises(ConnectorError):
            mailer.send(big)

    def test_token_error_never_shows_the_secret(self) -> None:
        def deny(_: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": "invalid_client",
                                             "error_description": "bad secret s3cret"})  # fmt: skip
        token = GraphToken(login_url="https://l", tenant="t", client_id="c", client_secret="s3cret",
                           transport=httpx.MockTransport(deny))  # fmt: skip
        with self.assertRaises(ConnectorError) as ctx:
            token.get()
        self.assertNotIn("s3cret", str(ctx.exception))

    def test_token_roles_decodes_the_payload(self) -> None:
        import base64

        payload = base64.urlsafe_b64encode(json.dumps({"roles": ["Mail.Send"]}).encode()).decode()
        self.assertEqual(token_roles(f"h.{payload.rstrip('=')}.s"), {"Mail.Send"})
        self.assertEqual(token_roles("garbage"), set())


if __name__ == "__main__":
    unittest.main()
