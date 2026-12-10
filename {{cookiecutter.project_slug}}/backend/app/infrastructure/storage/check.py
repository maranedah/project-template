"""Integration check for file storage: write, read, sign, delete a probe object.

Run by `python -m app.verify_integrations storage`. Never leaves the probe behind and
never prints the keys.
"""

from __future__ import annotations

import argparse
import uuid
from urllib.parse import urlsplit

import httpx

from app.domain.errors import DomainError
from app.infrastructure.connectors.report import Report
from app.infrastructure.storage.s3 import S3FileStorage
from app.settings import Settings

NAME = "storage"


def _provider(endpoint: str) -> str:
    host = (urlsplit(endpoint).hostname or "").lower()
    if not endpoint:
        return "AWS S3"
    if host.endswith("googleapis.com"):
        return "GCS"
    return "S3-compatible"


def check(settings: Settings, report: Report, args: argparse.Namespace) -> None:
    endpoint = settings.storage_endpoint
    where = urlsplit(endpoint).netloc or "aws"
    report.line(
        "OK", NAME, f"{_provider(endpoint)} at {where}, bucket {settings.storage_bucket}"
        f", region {settings.storage_region}",
    )  # fmt: skip
    storage = S3FileStorage(
        bucket=settings.storage_bucket,
        endpoint=endpoint or None,
        access_key=settings.storage_access_key or None,
        secret_key=settings.storage_secret_key or None,
        region=settings.storage_region,
        # No public endpoint: this check must reach the URL from where it runs (a container
        # cannot open the host-side address browsers use).
        public_endpoint=None,
    )
    key = f"verify/{uuid.uuid4().hex}.txt"
    payload = f"probe {uuid.uuid4().hex}".encode()
    try:
        storage.client.head_bucket(Bucket=settings.storage_bucket)
        storage.put(key, payload, "text/plain")
        if storage.get(key) != payload:
            report.line("FAIL", NAME, "what was read is not what was written")
            return
        url = storage.presigned_url(key, seconds=120, filename="probe.txt")
        signed = httpx.get(url, timeout=15)
        unsigned = httpx.get(url.split("?", 1)[0], timeout=15)
    except DomainError as exc:
        report.line("FAIL", NAME, f"{exc.code}: {exc}")
        return
    except Exception as exc:  # noqa: BLE001 — bucket probe raises botocore errors
        report.line("FAIL", NAME, f"{type(exc).__name__}: {exc}")
        return
    finally:
        try:
            storage.delete(key)
        except DomainError:
            report.line("WARN", NAME, "the probe object could not be deleted")
        storage.close()
    if signed.status_code != 200 or signed.content != payload:
        report.line("FAIL", NAME, f"presigned URL answered {signed.status_code}")
    elif unsigned.status_code == 200:
        report.line("FAIL", NAME, "the object is readable WITHOUT a signature (public bucket)")
    else:
        report.line("OK", NAME, "write, read, presigned URL, delete; unsigned read is denied")
