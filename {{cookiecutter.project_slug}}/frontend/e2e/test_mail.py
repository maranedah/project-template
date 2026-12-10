"""Mail round trip: provoke a real message through the backend's mailer, read it back.

Needs the stack up (`make up`). The message is sent by the integration check, the same
code path APP_MAIL_BACKEND selects in production. Set E2E_MAIL_TRIGGER to a shell command
containing `{to}` when the backend is not reachable with `docker compose` (e.g. a cloud
job); the default execs the check in the local backend container. The reader unit tests
need nothing.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import mail
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _stack_up() -> bool:
    try:
        mail._call("GET", f"{mail.MAIL_URL}/api/v1/info")
        return True
    except OSError:
        return False


@pytest.mark.skipif(not shutil.which("docker") or not _stack_up(), reason="stack (mailpit) not up")
def test_backend_mail_reaches_the_capture_mailbox() -> None:
    address = f"e2e-{uuid.uuid4().hex[:8]}@example.com"
    started = __import__("time").time()
    subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "python", "-m", "app.verify_integrations",
         "mail", "--send-to", address],
        cwd=ROOT, check=True, timeout=120,
    )  # fmt: skip
    found = mail.wait_for(address, "Prueba de correo", since=started, timeout=30)
    assert "Mensaje de prueba" in found.text


class _FakeMailpit(BaseHTTPRequestHandler):
    """Two pages of 100 + 1 messages; the wanted one is on the last page."""

    deleted: list[str] = []

    def log_message(self, *args: object) -> None:
        pass

    def _json(self, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if "/api/v1/message/" in self.path:
            return self._json({"Text": "hola", "HTML": "<p>hola</p>"})
        start = int(self.path.split("start=")[1].split("&")[0])
        total = [{"ID": f"m{i}", "Subject": "otro", "To": [{"Address": "x@example.com"}]}
                 for i in range(200)]  # fmt: skip
        total.append({"ID": "wanted", "Subject": "Hola [para: ana@example.com]",
                      "To": [{"Address": "capture@example.com"}]})  # fmt: skip
        self._json({"total": len(total), "messages": total[start:start + 100]})

    def do_DELETE(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _FakeMailpit.deleted += json.loads(body)["IDs"]
        self._json({})


class ReaderTests(unittest.TestCase):
    def test_follows_pagination_and_deletes_what_it_reads(self) -> None:
        server = HTTPServer(("127.0.0.1", 0), _FakeMailpit)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        original = mail.MAIL_URL
        mail.MAIL_URL = f"http://127.0.0.1:{server.server_port}"
        self.addCleanup(setattr, mail, "MAIL_URL", original)
        found = mail.wait_for("ana@example.com", "Hola", timeout=5)
        self.assertEqual(found.text, "hola")
        self.assertEqual(_FakeMailpit.deleted, ["wanted"])
