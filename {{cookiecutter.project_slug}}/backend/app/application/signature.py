"""Signature use case: validate a request, then ask the provider to sign."""

from __future__ import annotations

from app.domain.signature import (
    PdfSigner,
    SignatureEnvironment,
    SignatureMode,
    SignedPdf,
    validate_sign_request,
)


class SignatureService:
    def __init__(self, signer: PdfSigner) -> None:
        self._signer = signer

    @property
    def environment(self) -> SignatureEnvironment:
        """Show it in the UI: only PRODUCTION signatures have legal validity."""
        return self._signer.environment

    def sign(
        self,
        *,
        pdf: bytes,
        description: str,
        signer_run: str,
        mode: SignatureMode = SignatureMode.ATTENDED,
        otp: str | None = None,
    ) -> SignedPdf:
        code = validate_sign_request(pdf=pdf, signer_run=signer_run, mode=mode, otp=otp)
        return self._signer.sign_pdf(
            pdf=pdf,
            description=description,
            signer_run=signer_run,
            mode=mode,
            otp=code or None,
        )
