"""Signature use case: validate a request, ask the provider to sign, audit the attempt."""

from __future__ import annotations

from app.application.audit import AuditService
from app.domain.audit import Actor
from app.domain.errors import DomainError
from app.domain.signature import (
    PdfSigner,
    SignatureEnvironment,
    SignatureMode,
    SignedPdf,
    validate_sign_request,
)


class SignatureService:
    def __init__(self, signer: PdfSigner, audit: AuditService | None = None) -> None:
        self._signer = signer
        self._audit = audit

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
        actor: Actor | None = None,
    ) -> SignedPdf:
        """Every request is audited (`signature.sign` / `signature.fail`); the OTP and the
        RUN are never written to the log, only the hashes of the documents."""
        detail = {"mode": mode.value, "environment": self.environment.value}
        try:
            code = validate_sign_request(pdf=pdf, signer_run=signer_run, mode=mode, otp=otp)
            signed = self._signer.sign_pdf(
                pdf=pdf,
                description=description,
                signer_run=signer_run,
                mode=mode,
                otp=code or None,
            )
        except DomainError as exc:
            self._record(actor, "signature.fail", None, {**detail, "error": exc.code})
            raise
        self._record(
            actor,
            "signature.sign",
            signed.request_id,
            {
                **detail,
                "description": description[:200],
                "sha256_original": signed.sha256_original,
                "sha256_signed": signed.sha256_signed,
            },
        )
        return signed

    def _record(
        self, actor: Actor | None, action: str, request_id: str | None, detail: dict[str, object]
    ) -> None:
        if self._audit is not None:
            self._audit.record(
                actor or Actor(), action, "signature", request_id, detail=detail
            )
