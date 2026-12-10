"""SmtpMailer against a real local SMTP server with STARTTLS + AUTH (stdlib smtplib, real TLS).

A fake SMTP class cannot catch bugs inside smtplib's own state (e.g. STARTTLS without a
server hostname), nor whether the certificate is verified. This server speaks just enough
SMTP for that, on 127.0.0.1 with a self-signed certificate made by `cryptography`.
"""

from __future__ import annotations

import base64
import datetime as dt
import ipaddress
import socket
import socketserver
import ssl
import tempfile
import threading
import unittest
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.domain.errors import ConnectorError
from app.domain.mail import MailMessage
from app.infrastructure.mail.smtp import SmtpMailer

USER, PASSWORD = "relay@example.com", "app-password"


def _self_signed(directory: Path) -> tuple[Path, Path]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = directory / "cert.pem", directory / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert_path, key_path


class _Handler(socketserver.StreamRequestHandler):
    server: _SmtpServer

    def _reply(self, line: str) -> None:
        self.wfile.write(f"{line}\r\n".encode())
        self.wfile.flush()

    def handle(self) -> None:
        self.server.connections += 1
        tls = False
        self._reply("220 localhost test ESMTP")
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            command = raw.decode().strip()
            verb = command.split(" ", 1)[0].upper()
            self.server.commands.append(verb)
            if verb in ("EHLO", "HELO"):
                extensions = ["250-localhost"]
                extensions.append("250 AUTH PLAIN" if tls else "250 STARTTLS")
                for line in extensions:
                    self._reply(line)
            elif verb == "STARTTLS":
                self._reply("220 ready")
                try:
                    secure = self.server.tls.wrap_socket(self.connection, server_side=True)
                except (ssl.SSLError, OSError):
                    return  # the client refused our certificate
                self.connection = secure
                self.rfile = secure.makefile("rb")
                self.wfile = secure.makefile("wb")
                tls = True
            elif verb == "AUTH":
                decoded = base64.b64decode(command.split(" ")[2]).split(b"\0")
                ok = decoded[1:] == [USER.encode(), PASSWORD.encode()]
                self._reply("235 ok" if ok else "535 bad credentials")
            elif verb in ("MAIL", "RCPT", "RSET", "NOOP"):
                self._reply("250 ok")
            elif verb == "DATA":
                self._reply("354 go")
                while self.rfile.readline() not in (b".\r\n", b""):
                    pass
                self.server.delivered += 1
                self._reply("250 queued")
                if self.server.drop_after_each_message:
                    return  # simulate a relay that closes the session
            elif verb == "QUIT":
                self._reply("221 bye")
                return
            else:
                self._reply("502 not implemented")


class _SmtpServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, tls: ssl.SSLContext) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.tls = tls
        self.commands: list[str] = []
        self.connections = 0
        self.delivered = 0
        self.drop_after_each_message = False


def _message(subject: str = "Hola") -> MailMessage:
    return MailMessage(to=("ana@example.com",), subject=subject, text="cuerpo")


class SmtpTlsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        cert, key = _self_signed(Path(self._dir.name))
        server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_tls.load_cert_chain(cert, key)
        self.server = _SmtpServer(server_tls)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        self.trusting = ssl.create_default_context(cafile=str(cert))

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._dir.cleanup()

    def mailer(self, **overrides: object) -> SmtpMailer:
        options: dict[str, object] = {
            "host": "localhost", "port": self.port, "sender": "noreply@example.com",
            "user": USER, "password": PASSWORD, "starttls": True, "timeout": 5.0,
            "tls_context": self.trusting,
        }  # fmt: skip
        options.update(overrides)
        return SmtpMailer(**options)  # type: ignore[arg-type]

    def test_starttls_auth_and_send_with_real_smtplib(self) -> None:
        self.mailer().send(_message())
        self.assertEqual(self.server.delivered, 1)
        self.assertLess(self.server.commands.index("STARTTLS"), self.server.commands.index("AUTH"))

    def test_untrusted_certificate_fails_at_starttls_before_auth(self) -> None:
        # Default context = system CAs only: the self-signed relay must be rejected.
        with self.assertRaises(ConnectorError) as caught:
            self.mailer(tls_context=None).send(_message())
        self.assertIn("SMTP starttls", str(caught.exception))
        self.assertNotIn("AUTH", self.server.commands)  # the password never left
        self.assertEqual(self.server.connections, 1)  # the adapter itself does not retry

    def test_wrong_password_is_an_auth_stage_error(self) -> None:
        with self.assertRaises(ConnectorError) as caught:
            self.mailer(password="wrong").send(_message())
        self.assertIn("SMTP auth", str(caught.exception))
        self.assertNotIn("wrong", str(caught.exception))

    def test_connection_refused_is_a_connect_stage_error(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            free_port = probe.getsockname()[1]
        with self.assertRaises(ConnectorError) as caught:
            self.mailer(port=free_port).send(_message())
        self.assertIn("SMTP connect", str(caught.exception))

    def test_batch_reuses_one_session(self) -> None:
        mailer = self.mailer()
        with mailer.batch():
            for i in range(5):
                mailer.send(_message(f"m{i}"))
        self.assertEqual((self.server.delivered, self.server.connections), (5, 1))

    def test_batch_reconnects_once_when_the_relay_drops_the_session(self) -> None:
        self.server.drop_after_each_message = True
        mailer = self.mailer()
        with mailer.batch():
            mailer.send(_message("uno"))
            mailer.send(_message("dos"))
        self.assertEqual((self.server.delivered, self.server.connections), (2, 2))


if __name__ == "__main__":
    unittest.main()
