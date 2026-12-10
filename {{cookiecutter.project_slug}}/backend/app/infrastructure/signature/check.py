"""Integration check for FirmaGob: sign a generated PDF in unattended mode.

`python -m app.verify_integrations signature [--run 22222222]`.

- simulator / test: uses the unattended RUN the provider publishes for its test
  environment (`22222222`; confirm it in the official guide) unless `--run` is given.
- production: skipped unless `--run` names a RUN with an unattended certificate, because
  a production signature is a real, legally valid act.
Attended signing needs a person's OTP, so it is exercised by hand, not here.
"""

from __future__ import annotations

import argparse
from urllib.parse import urlsplit

from app.domain.errors import DomainError
from app.domain.signature import SignatureEnvironment, SignatureMode
from app.infrastructure.connectors.report import Report
from app.infrastructure.signature.firmagob import FirmaGobSigner
from app.infrastructure.signature.pdf import minimal_pdf
from app.settings import Settings

NAME = "signature"
PUBLISHED_UNATTENDED_TEST_RUN = "22222222"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--run", help="signature: RUN (no check digit) with an unattended certificate")


def check(settings: Settings, report: Report, args: argparse.Namespace) -> None:
    signer = FirmaGobSigner.from_settings(settings.model_copy(update={"firmagob_test_run": ""}))
    environment = signer.environment
    where = urlsplit(settings.firmagob_base_url).netloc
    report.line("OK", NAME, f"environment {environment.value} at {where}")
    run = args.run or (
        "" if environment is SignatureEnvironment.PRODUCTION else PUBLISHED_UNATTENDED_TEST_RUN
    )
    if not run:
        report.line("SKIPPED", NAME, "production: pass --run of an unattended certificate")
        signer.close()
        return
    try:
        signed = signer.sign_pdf(
            pdf=minimal_pdf("Integration check, no effect."),
            description="Integration check",
            signer_run=run,
            mode=SignatureMode.UNATTENDED,
        )
    except DomainError as exc:
        report.line("FAIL", NAME, f"unattended signature: {exc.code}: {exc}")
        return
    finally:
        signer.close()
    report.line(
        "OK", NAME, f"unattended signature, request {signed.request_id}, "
        f"{len(signed.pdf)} signed bytes",
    )  # fmt: skip
