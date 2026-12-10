"""FirmaGob adapter, API v2 (Secretaría de Gobierno Digital).

Contract (https://wikiguias.digital.gob.cl/Manuales/integracion-api-firma):

- `POST {base}/files/tickets` with JSON `{api_token_key, token, files[]}`.
- `token`: HS256 JWT signed with the application secret; claims `entity`, `run` (no dots,
  dash or check digit), `expiration` (Chile local time, `YYYY-MM-DDTHH:MM:SS`, at most 30
  minutes ahead) and `purpose` (the certificate purpose registered with the RA).
- Attended signing sends the holder's code in the `OTP` header; unattended sends none.
- `files[]`: `{content-type, content (base64), description, checksum (SHA-256)}`.
- Response: `files[]` with `status` (`OK`), `content` (signed PDF, base64) and
  `checksum_original`; `metadata.otpExpired`; `idSolicitud`.

The local simulator (`fakes/fake-firmagob`) speaks the same contract, so local runs and the
real service share this code. Secrets (the HS256 secret, `api_token_key`, tokens, the OTP)
never reach an error message or a log.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.domain.errors import ConnectorError
from app.domain.signature import (
    OtpBlockedError,
    OtpExpiredError,
    OtpInvalidError,
    SignatureConfigError,
    SignatureEnvironment,
    SignatureMode,
    SignedPdf,
    SignerWithoutCertificateError,
    run_without_check_digit,
)
from app.infrastructure.connectors.http import HttpClient, TokenBucketRateLimiter
from app.settings import Settings

log = logging.getLogger(__name__)

# FirmaGob reads `expiration` as Chile local time, whatever APP_TIMEZONE says.
_CHILE = ZoneInfo("America/Santiago")
# The token lives just long enough for one request (the API accepts up to 30 minutes).
TOKEN_TTL = timedelta(minutes=5)
_JWT = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*")
DEV_SECRET = "fake-firmagob-secret"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def hs256_jwt(claims: dict[str, Any], secret: str) -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64url(json.dumps(claims, separators=(",", ":"), ensure_ascii=False).encode())
    mac = hmac.new(secret.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{_b64url(mac)}"


class FirmaGobSigner:
    """Synchronous (httpx) client of FirmaGob API v2."""

    def __init__(
        self,
        *,
        base_url: str,
        api_token: str,
        secret: str,
        entity: str,
        purpose_attended: str = "Propósito General",
        purpose_unattended: str = "Desatendido",
        environment: SignatureEnvironment = SignatureEnvironment.SIMULATOR,
        test_run: str = "",
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if environment is SignatureEnvironment.PRODUCTION:
            if test_run:
                raise SignatureConfigError("APP_FIRMAGOB_TEST_RUN solo se admite fuera de producción.")
            if secret in {"", DEV_SECRET}:
                raise SignatureConfigError("APP_FIRMAGOB_SECRET debe definirse para firmar en producción.")
        self.environment = environment
        self._url = f"{base_url.rstrip('/')}/files/tickets"
        self._api_token = api_token
        self._secret = secret
        self._entity = entity
        self._purposes = {
            SignatureMode.ATTENDED: purpose_attended,
            SignatureMode.UNATTENDED: purpose_unattended,
        }
        self._test_run = run_without_check_digit(test_run)
        self._http = HttpClient(
            connector_name="FirmaGob",
            timeout=timeout,
            transport=transport,
            rate_limiter=TokenBucketRateLimiter(rate=10.0),
        )

    @classmethod
    def from_settings(
        cls, settings: Settings, *, transport: httpx.BaseTransport | None = None
    ) -> FirmaGobSigner:
        try:
            environment = SignatureEnvironment(settings.firmagob_environment)
        except ValueError as exc:
            raise SignatureConfigError(
                "APP_FIRMAGOB_ENVIRONMENT debe ser simulator, test o production."
            ) from exc
        return cls(
            base_url=settings.firmagob_base_url,
            api_token=settings.firmagob_api_token,
            secret=settings.firmagob_secret,
            entity=settings.firmagob_entity,
            purpose_attended=settings.firmagob_purpose_attended,
            purpose_unattended=settings.firmagob_purpose_unattended,
            environment=environment,
            test_run=settings.firmagob_test_run,
            timeout=settings.firmagob_timeout_seconds,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def token(self, run: str, mode: SignatureMode, *, now: datetime | None = None) -> str:
        """JWT of one request. `expiration` is Chile local time, without zone."""
        expires = ((now or datetime.now(UTC)) + TOKEN_TTL).astimezone(_CHILE)
        claims = {
            "entity": self._entity,
            "run": run,
            "expiration": expires.strftime("%Y-%m-%dT%H:%M:%S"),
            "purpose": self._purposes[mode],
        }
        return hs256_jwt(claims, self._secret)

    def sign_pdf(
        self,
        *,
        pdf: bytes,
        description: str,
        signer_run: str,
        mode: SignatureMode,
        otp: str | None = None,
    ) -> SignedPdf:
        # In test and simulator the published RUN signs for anyone; production never does.
        run = self._test_run or run_without_check_digit(signer_run)
        original_sha = hashlib.sha256(pdf).hexdigest()
        body = {
            "api_token_key": self._api_token,
            "token": self.token(run, mode),
            "files": [
                {
                    "content-type": "application/pdf",
                    "content": base64.b64encode(pdf).decode("ascii"),
                    "description": description[:200],
                    "checksum": original_sha,
                }
            ],
        }
        headers = {"OTP": (otp or "").strip()} if mode is SignatureMode.ATTENDED else {}
        response = self._http.post(self._url, json=body, headers=headers, return_4xx=True)
        if response.status_code >= 400:
            raise self._error(response)
        return self._result(self._http.parse_json(response), original_sha)

    def _result(self, body: dict[str, Any], original_sha: str) -> SignedPdf:
        metadata = body.get("metadata") or {}
        if metadata.get("otpExpired") or metadata.get("OTP_expired"):
            raise OtpExpiredError("El código OTP expiró antes de firmar. Ingrese uno nuevo.")
        files = body.get("files")
        if not isinstance(files, list) or not files:
            raise ConnectorError("FirmaGob: respuesta sin archivos firmados")
        item = files[0]
        status = str(item.get("status") or "")
        if status.upper() != "OK":
            raise ConnectorError(f"FirmaGob no firmó el documento (status {status or 'vacío'})")
        if str(item.get("checksum_original") or "").lower() != original_sha:
            raise ConnectorError("FirmaGob: el checksum_original no corresponde al PDF enviado")
        try:
            signed = base64.b64decode(str(item.get("content") or ""), validate=True)
        except ValueError as exc:
            raise ConnectorError("FirmaGob: el contenido firmado no es base64 válido") from exc
        if not signed.startswith(b"%PDF"):
            raise ConnectorError("FirmaGob: el contenido firmado no es un PDF")
        signed_sha = hashlib.sha256(signed).hexdigest()
        reported = item.get("checksum_signed") or item.get("checksum")
        if reported and str(reported).lower() != signed_sha:
            raise ConnectorError("FirmaGob: el checksum del PDF firmado no coincide")
        return SignedPdf(
            request_id=str(body.get("idSolicitud") or f"FG-{signed_sha[:24]}"),
            sha256_original=original_sha,
            sha256_signed=signed_sha,
            signed_at=datetime.now(UTC),
            pdf=signed,
        )

    def _error(self, response: httpx.Response) -> Exception:
        """Translate a 4xx into a domain error; the message never carries a secret."""
        try:
            detail = str(response.json().get("error") or "")
        except (ValueError, AttributeError):
            detail = response.text[:300]
        detail = self._mask(detail)
        lowered = detail.lower()
        status = response.status_code
        log.warning("FirmaGob rejected the request: %s %s", status, detail)
        if status == 429:
            return OtpBlockedError(
                "Se superaron los intentos con un código OTP inválido. Espere el siguiente "
                "código de su aplicación de autenticación."
            )
        if "otp" in lowered:
            return OtpInvalidError(
                "El código OTP no es válido o ya expiró. Ingrese el código vigente de su "
                "aplicación de autenticación."
            )
        if status == 404 and ("certificado" in lowered or "run" in lowered):
            return SignerWithoutCertificateError(
                "FirmaGob no tiene un certificado de firma avanzada vigente para este RUN con "
                "el propósito configurado."
            )
        return SignatureConfigError(f"FirmaGob rechazó la solicitud ({status}): {detail}")

    def _mask(self, text: str) -> str:
        text = _JWT.sub("«token»", text)
        for secret in (self._secret, self._api_token):
            if secret and len(secret) >= 6:
                text = text.replace(secret, "***")
        return text
