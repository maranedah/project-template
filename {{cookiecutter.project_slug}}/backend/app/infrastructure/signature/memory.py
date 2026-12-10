"""In-memory twin of the FirmaGob adapter, for tests and offline runs.

Mirrors the observable rules: attended signing needs the fixed test OTP, five wrong codes
in a row block the signer until a correct one, unattended needs none.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from app.domain.signature import (
    OtpBlockedError,
    OtpInvalidError,
    SignatureEnvironment,
    SignatureMode,
    SignedPdf,
    run_without_check_digit,
)

MAX_WRONG_OTP = 5


class InMemoryPdfSigner:
    environment = SignatureEnvironment.SIMULATOR

    def __init__(self, otp: str = "123456") -> None:
        self._otp = otp
        self._wrong: dict[str, int] = {}
        self.signed: list[SignedPdf] = []

    def sign_pdf(
        self,
        *,
        pdf: bytes,
        description: str,
        signer_run: str,
        mode: SignatureMode,
        otp: str | None = None,
    ) -> SignedPdf:
        run = run_without_check_digit(signer_run)
        if mode is SignatureMode.ATTENDED and otp != self._otp:
            if self._wrong.get(run, 0) >= MAX_WRONG_OTP:
                raise OtpBlockedError("Demasiados intentos con un código OTP inválido.")
            self._wrong[run] = self._wrong.get(run, 0) + 1
            raise OtpInvalidError("El código OTP no es válido o ya expiró.")
        self._wrong.pop(run, None)
        signed = pdf + f"\n% simulated signature run={run}\n".encode()
        result = SignedPdf(
            request_id=f"MEM-{len(self.signed) + 1}",
            sha256_original=hashlib.sha256(pdf).hexdigest(),
            sha256_signed=hashlib.sha256(signed).hexdigest(),
            signed_at=datetime.now(UTC),
            pdf=signed,
        )
        self.signed.append(result)
        return result
