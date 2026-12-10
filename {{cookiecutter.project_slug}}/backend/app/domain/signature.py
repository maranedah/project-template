"""Advanced electronic signature of PDFs (Chile: FirmaGob).

Two modes, as the provider models them:
- ATTENDED: the certificate holder authorises each signature with a one-time code (OTP)
  from their authenticator app. A person signs.
- UNATTENDED: no OTP; the certificate is enabled for the application itself (an institutional
  seal). Requested separately from the attended purpose.

Adapter: app.infrastructure.signature. Who requests access to each environment:
docs/03-technical/01-project-organization/05-firmagob.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from app.domain.errors import ConnectorError, DomainError

# The provider rejects a request (base64 body included) larger than 5 MB.
MAX_REQUEST_BYTES = 5 * 1024 * 1024
_OTP = re.compile(r"\d{6,8}")


class SignatureMode(StrEnum):
    ATTENDED = "attended"
    UNATTENDED = "unattended"


class SignatureEnvironment(StrEnum):
    """Who issues the signature. SIMULATOR: the local `fake-firmagob`. TEST: the provider's
    certification environment (real API, no legal validity). PRODUCTION: legally valid."""

    SIMULATOR = "simulator"
    TEST = "test"
    PRODUCTION = "production"


class SignatureError(DomainError):
    """The signature was not made for a reason the signer can act on (message in Spanish)."""

    code = "signature_error"


class OtpRequiredError(SignatureError):
    code = "otp_required"


class OtpInvalidError(SignatureError):
    code = "otp_invalid"


class OtpExpiredError(SignatureError):
    code = "otp_expired"


class OtpBlockedError(SignatureError):
    """Too many wrong codes: the provider blocks the signer until a correct one arrives."""

    code = "otp_blocked"


class SignerWithoutRunError(SignatureError):
    code = "signer_without_run"


class SignerWithoutCertificateError(SignatureError):
    code = "signer_without_certificate"


class DocumentTooLargeError(SignatureError):
    code = "signature_document_too_large"


class SignatureConfigError(ConnectorError):
    """The integration is misconfigured (wrong token, secret or entity): not the signer's doing."""

    code = "signature_config"


@dataclass(frozen=True, slots=True)
class SignedPdf:
    """`request_id`: the provider's `idSolicitud`. `sha256_original` is the hash of the PDF
    sent (the provider echoes it as `checksum_original`); `sha256_signed` of the one returned."""

    request_id: str
    sha256_original: str
    sha256_signed: str
    signed_at: datetime
    pdf: bytes


class PdfSigner(Protocol):
    environment: SignatureEnvironment

    def sign_pdf(
        self,
        *,
        pdf: bytes,
        description: str,
        signer_run: str,
        mode: SignatureMode,
        otp: str | None = None,
    ) -> SignedPdf:
        """Sign `pdf` as the holder of `signer_run`. Raises `SignatureError` subclasses for
        OTP and certificate problems, `ConnectorError` when the service fails."""
        ...


def run_without_check_digit(run: str) -> str:
    """`"30.101.111-5"` -> `"30101111"`: the provider wants the RUN without dots, dash or DV.
    Returns `""` when the value is not a RUN."""
    cleaned = re.sub(r"[.\s]", "", run or "")
    if "-" in cleaned:
        cleaned = cleaned.split("-", 1)[0]
    return cleaned if cleaned.isdigit() else ""


def validate_sign_request(*, pdf: bytes, signer_run: str, mode: SignatureMode, otp: str | None) -> str:
    """Check a request before it leaves the system; returns the OTP to send (`""` if none)."""
    code = (otp or "").strip()
    if mode is SignatureMode.ATTENDED and not _OTP.fullmatch(code):
        raise OtpRequiredError("Ingrese el código OTP de 6 dígitos de su aplicación de autenticación.")
    if not run_without_check_digit(signer_run):
        raise SignerWithoutRunError(
            "Su cuenta no tiene RUN registrado: la firma se emite con el RUN del titular."
        )
    if len(pdf) * 4 // 3 > MAX_REQUEST_BYTES:
        raise DocumentTooLargeError("El documento excede los 5 MB que admite la firma.")
    if not pdf.startswith(b"%PDF"):
        raise SignatureError("Solo se pueden firmar documentos PDF.", code="signature_not_pdf")
    return code
