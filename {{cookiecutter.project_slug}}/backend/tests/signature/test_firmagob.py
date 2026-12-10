"""FirmaGob adapter against the real simulator code (fakes/fake-firmagob/main.py), in
process: the adapter and the fake must keep speaking the same contract."""

import base64
import hashlib
import hmac
import importlib.util
import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
from fastapi.testclient import TestClient

from app.application.audit import AuditService
from app.application.signature import SignatureService
from app.domain.audit import Actor, AuditFilter
from app.domain.clock import FixedClock
from app.domain.errors import ConnectorError
from app.domain.signature import (
    DocumentTooLargeError,
    OtpBlockedError,
    OtpInvalidError,
    OtpRequiredError,
    SignatureConfigError,
    SignatureEnvironment,
    SignatureError,
    SignatureMode,
    SignerWithoutRunError,
    run_without_check_digit,
)
from app.infrastructure.persistence.audit import InMemoryAuditLog
from app.infrastructure.signature.firmagob import FirmaGobSigner, hs256_jwt
from app.infrastructure.signature.memory import InMemoryPdfSigner
from app.infrastructure.signature.pdf import minimal_pdf

FAKE_PATH = Path(__file__).resolve().parents[3] / "fakes" / "fake-firmagob" / "main.py"


def _load_fake() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fake_firmagob_main", FAKE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _ThroughFake(httpx.BaseTransport):
    """Routes the adapter's requests into the fake's ASGI app."""

    def __init__(self, fake: ModuleType) -> None:
        self._client = TestClient(fake.app)
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self._client.request(
            request.method, str(request.url), content=request.content, headers=request.headers
        )
        return httpx.Response(reply.status_code, headers=reply.headers, content=reply.content)


class FirmaGobAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = _load_fake()
        self.transport = _ThroughFake(self.fake)
        self.signer = self._signer()
        self.pdf = minimal_pdf("test")

    def _signer(self, **overrides: Any) -> FirmaGobSigner:
        options: dict[str, Any] = {
            "base_url": "http://fake/firma/v2",
            "api_token": "fake-key",
            "secret": "fake-firmagob-secret",
            "entity": "Test entity",
            "transport": self.transport,
        }
        return FirmaGobSigner(**{**options, **overrides})

    def _sign(self, mode: SignatureMode, otp: str | None, run: str = "30.101.111-5") -> Any:
        return self.signer.sign_pdf(
            pdf=self.pdf, description="doc", signer_run=run, mode=mode, otp=otp
        )

    def test_attended_signature_with_the_test_otp(self) -> None:
        signed = self._sign(SignatureMode.ATTENDED, "123456")
        self.assertTrue(signed.pdf.startswith(self.pdf))
        self.assertIn(b"FIRMA SIMULADA", signed.pdf)
        self.assertEqual(signed.sha256_original, hashlib.sha256(self.pdf).hexdigest())
        self.assertEqual(signed.sha256_signed, hashlib.sha256(signed.pdf).hexdigest())
        self.assertTrue(signed.request_id)
        request = self.transport.requests[-1]
        self.assertEqual(request.headers["OTP"], "123456")
        sent = json.loads(request.content)
        self.assertEqual(base64.b64decode(sent["files"][0]["content"]), self.pdf)

    def test_run_is_sent_without_dots_dash_and_check_digit(self) -> None:
        self._sign(SignatureMode.UNATTENDED, None)
        token = json.loads(self.transport.requests[-1].content)["token"]
        claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
        self.assertEqual(claims["run"], "30101111")
        self.assertEqual(claims["purpose"], "Desatendido")

    def test_unattended_sends_no_otp_header(self) -> None:
        self._sign(SignatureMode.UNATTENDED, None)
        self.assertNotIn("OTP", self.transport.requests[-1].headers)

    def test_wrong_otp_then_blocked_after_five_then_recovers(self) -> None:
        for _ in range(5):
            with self.assertRaises(OtpInvalidError):
                self._sign(SignatureMode.ATTENDED, "000000", run="12.345.678-9")
        with self.assertRaises(OtpBlockedError):
            self._sign(SignatureMode.ATTENDED, "000000", run="12.345.678-9")
        self._sign(SignatureMode.ATTENDED, "123456", run="12.345.678-9")

    def test_wrong_secret_is_a_configuration_error_without_leaking_it(self) -> None:
        signer = self._signer(secret="another-secret")
        with self.assertRaises(SignatureConfigError) as raised:
            signer.sign_pdf(
                pdf=self.pdf, description="d", signer_run="1", mode=SignatureMode.UNATTENDED
            )
        self.assertNotIn("another-secret", str(raised.exception))

    def test_test_run_replaces_the_signer_run(self) -> None:
        signer = self._signer(test_run="11.111.111-1")
        signer.sign_pdf(
            pdf=self.pdf, description="d", signer_run="99", mode=SignatureMode.UNATTENDED
        )
        token = json.loads(self.transport.requests[-1].content)["token"]
        claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
        self.assertEqual(claims["run"], "11111111")

    def test_production_refuses_the_dev_secret_and_a_test_run(self) -> None:
        with self.assertRaises(SignatureConfigError):
            self._signer(environment=SignatureEnvironment.PRODUCTION)
        with self.assertRaises(SignatureConfigError):
            self._signer(
                environment=SignatureEnvironment.PRODUCTION, secret="real-secret", test_run="1"
            )

    def test_service_down_is_a_connector_error(self) -> None:
        def boom(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        signer = self._signer(transport=httpx.MockTransport(boom))
        with self.assertRaises(ConnectorError):
            signer.sign_pdf(
                pdf=self.pdf, description="d", signer_run="1", mode=SignatureMode.UNATTENDED
            )

    def test_jwt_is_a_standard_hs256_token(self) -> None:
        header, body, signature = hs256_jwt({"a": 1}, "k").split(".")
        self.assertEqual(
            json.loads(base64.urlsafe_b64decode(header + "==")), {"alg": "HS256", "typ": "JWT"}
        )
        self.assertEqual(json.loads(base64.urlsafe_b64decode(body + "==")), {"a": 1})
        mac = hmac.new(b"k", f"{header}.{body}".encode(), hashlib.sha256).digest()
        self.assertEqual(base64.urlsafe_b64decode(signature + "=="), mac)


class SignatureRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.memory = InMemoryPdfSigner()
        self.service = SignatureService(self.memory)
        self.pdf = minimal_pdf("x")

    def test_attended_needs_a_six_digit_otp(self) -> None:
        for otp in (None, "", "12345", "abcdef"):
            with self.subTest(otp=otp), self.assertRaises(OtpRequiredError):
                self.service.sign(pdf=self.pdf, description="d", signer_run="1-9", otp=otp)

    def test_signer_needs_a_run(self) -> None:
        with self.assertRaises(SignerWithoutRunError):
            self.service.sign(pdf=self.pdf, description="d", signer_run="", otp="123456")

    def test_size_and_format_limits(self) -> None:
        with self.assertRaises(DocumentTooLargeError):
            self.service.sign(
                pdf=b"%PDF" + b"0" * (4 * 1024 * 1024),
                description="d",
                signer_run="1-9",
                mode=SignatureMode.UNATTENDED,
            )
        with self.assertRaises(SignatureError):
            self.service.sign(
                pdf=b"not a pdf", description="d", signer_run="1-9", mode=SignatureMode.UNATTENDED
            )

    def test_signs_through_the_twin(self) -> None:
        signed = self.service.sign(pdf=self.pdf, description="d", signer_run="1-9", otp="123456")
        self.assertEqual(self.memory.signed, [signed])
        self.assertIs(self.service.environment, SignatureEnvironment.SIMULATOR)

    def test_run_without_check_digit(self) -> None:
        self.assertEqual(run_without_check_digit("30.101.111-5"), "30101111")
        self.assertEqual(run_without_check_digit("12345678"), "12345678")
        self.assertEqual(run_without_check_digit("abc"), "")


class MinimalPdfTests(unittest.TestCase):
    def test_xref_offsets_point_at_the_objects(self) -> None:
        pdf = minimal_pdf("Hola (mundo)")
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))
        start = int(pdf.rsplit(b"startxref\n", 1)[1].split()[0])
        self.assertTrue(pdf[start:].startswith(b"xref"))
        lines = pdf[start:].split(b"\n")
        offsets = [int(line.split()[0]) for line in lines[3:8]]
        for number, offset in enumerate(offsets, start=1):
            self.assertTrue(pdf[offset:].startswith(f"{number} 0 obj".encode()))


if __name__ == "__main__":
    unittest.main()


class SignatureAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.log = InMemoryAuditLog()
        audit = AuditService(self.log, FixedClock(datetime(2026, 1, 2, tzinfo=UTC)))
        self.service = SignatureService(InMemoryPdfSigner(), audit)
        self.pdf = minimal_pdf("x")
        self.ana = Actor("u1", "Ana")

    def test_success_is_audited_without_otp_or_run(self) -> None:
        signed = self.service.sign(
            pdf=self.pdf, description="acta", signer_run="1.234.567-8", otp="123456", actor=self.ana
        )
        (event,) = self.log.for_entity("signature", signed.request_id)
        self.assertEqual((event.action, event.actor), ("signature.sign", self.ana))
        self.assertEqual(event.detail["sha256_signed"], signed.sha256_signed)
        text = repr(event)
        self.assertNotIn("123456", text)
        self.assertNotIn("1.234.567", text)

    def test_failure_is_audited_with_its_code(self) -> None:
        with self.assertRaises(OtpInvalidError):
            self.service.sign(
                pdf=self.pdf, description="acta", signer_run="1-9", otp="000000", actor=self.ana
            )
        (event,) = self.log._matching(AuditFilter(action="signature.fail"))
        self.assertEqual(event.detail["error"], "otp_invalid")
        self.assertNotIn("000000", repr(event))
