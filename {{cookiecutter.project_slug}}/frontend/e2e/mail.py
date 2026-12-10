"""Read the capture mailbox in e2e tests (stdlib only).

Two readers, same interface (`wait_for`, `count_for`):
* Mailpit (local, default): the catcher's REST API, E2E_MAIL_URL.
* Microsoft Graph (cloud, E2E_MAIL_READER=graph): the capture mailbox E2E_MAIL_MAILBOX,
  with the app credentials APP_GRAPH_TENANT_ID / _CLIENT_ID / _CLIENT_SECRET (never printed).

A message is found by its recipient: either an address in To/Cc (no redirect) or the subject
suffix ` [para: <address>]` that APP_MAIL_REDIRECT_TO adds. Give each test its own unique
address. Both readers follow pagination (other mail, e.g. the scheduler's, can bury a
test's message) and delete the message they return, so mailboxes do not fill up.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

MAIL_URL = os.environ.get("E2E_MAIL_URL", "http://localhost:{{ cookiecutter.mail_port }}")
READER = os.environ.get("E2E_MAIL_READER", "mailpit")
MAILBOX = os.environ.get("E2E_MAIL_MAILBOX", "")
GRAPH = "https://graph.microsoft.com/v1.0"
PAGE = 100
MAX_MESSAGES = 2000


@dataclass
class Mail:
    subject: str
    text: str
    html: str
    to: list[str]
    raw: dict[str, Any] = field(repr=False, default_factory=dict)


def _call(method: str, url: str, headers: dict[str, str] | None = None,
          body: bytes | None = None) -> Any:  # fmt: skip
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    with urllib.request.urlopen(request, timeout=30) as resp:
        data = resp.read()
    return json.loads(data) if data and resp.headers.get_content_type() == "application/json" else None


def _matches(recipient: str, subject: str, addresses: list[str], subject_contains: str) -> bool:
    wanted = recipient.lower()
    marker = f"[para: {wanted}]"
    hit = marker in subject.lower() or wanted in (a.lower() for a in addresses)
    return hit and subject_contains.lower() in subject.lower()


# ── Mailpit ─────────────────────────────────────────────────────────────────────────────
def _mailpit_all() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    while len(found) < MAX_MESSAGES:
        page = _call("GET", f"{MAIL_URL}/api/v1/messages?start={len(found)}&limit={PAGE}")
        batch = page.get("messages") or []
        found += batch
        if len(batch) < PAGE or len(found) >= page.get("total", 0):
            return found
    return found


def _mailpit_find(recipient: str, subject_contains: str) -> Mail | None:
    for m in _mailpit_all():
        addresses = [a["Address"] for a in (m.get("To") or []) + (m.get("Cc") or [])]
        if _matches(recipient, m.get("Subject", ""), addresses, subject_contains):
            detail = _call("GET", f"{MAIL_URL}/api/v1/message/{m['ID']}")
            _call("DELETE", f"{MAIL_URL}/api/v1/messages", {"Content-Type": "application/json"},
                  json.dumps({"IDs": [m["ID"]]}).encode())  # fmt: skip
            return Mail(m.get("Subject", ""), detail.get("Text", ""), detail.get("HTML", ""),
                        addresses, detail)  # fmt: skip
    return None


# ── Microsoft Graph ─────────────────────────────────────────────────────────────────────
_token: dict[str, Any] = {"value": None, "expires": 0.0}


def _graph_headers() -> dict[str, str]:
    if _token["value"] is None or time.time() > _token["expires"] - 60:
        try:
            tenant, cid, secret = (os.environ[f"APP_GRAPH_{k}"]
                                   for k in ("TENANT_ID", "CLIENT_ID", "CLIENT_SECRET"))  # fmt: skip
        except KeyError as exc:
            raise RuntimeError(f"{exc.args[0]} is not set: the graph reader needs the app credentials") from None
        form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cid,
                                       "client_secret": secret,
                                       "scope": "https://graph.microsoft.com/.default"})  # fmt: skip
        token = _call("POST", f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                      {"Content-Type": "application/x-www-form-urlencoded"}, form.encode())  # fmt: skip
        _token["value"], _token["expires"] = token["access_token"], time.time() + int(token["expires_in"])
    return {"Authorization": f"Bearer {_token['value']}",
            "Prefer": 'outlook.body-content-type="text"'}  # fmt: skip


def _graph_all(since_iso: str) -> list[dict[str, Any]]:
    if not MAILBOX:
        raise RuntimeError("E2E_MAIL_MAILBOX is not set: the graph reader needs the capture mailbox")
    query = urllib.parse.urlencode({
        "$filter": f"receivedDateTime ge {since_iso}", "$orderby": "receivedDateTime desc",
        "$top": PAGE, "$select": "id,subject,body,toRecipients,ccRecipients"})  # fmt: skip
    url: str | None = f"{GRAPH}/users/{urllib.parse.quote(MAILBOX)}/mailFolders/inbox/messages?{query}"
    found: list[dict[str, Any]] = []
    while url and len(found) < MAX_MESSAGES:
        page = _call("GET", url, _graph_headers())
        found += page.get("value", [])
        url = page.get("@odata.nextLink")
    return found


def _graph_find(recipient: str, subject_contains: str, since: float) -> Mail | None:
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since - 120))
    for m in _graph_all(iso):
        addresses = [r["emailAddress"]["address"]
                     for r in (m.get("toRecipients") or []) + (m.get("ccRecipients") or [])]  # fmt: skip
        if _matches(recipient, m.get("subject") or "", addresses, subject_contains):
            _call("DELETE", f"{GRAPH}/users/{urllib.parse.quote(MAILBOX)}/messages/{m['id']}",
                  _graph_headers())  # fmt: skip
            body = (m.get("body") or {}).get("content", "")
            return Mail(m.get("subject") or "", body, "", addresses, m)
    return None


# ── Public interface ────────────────────────────────────────────────────────────────────
def wait_for(recipient: str, subject_contains: str = "", since: float | None = None,
             timeout: float = 60.0) -> Mail:  # fmt: skip
    """Wait for the message meant for `recipient`; return it and delete it from the mailbox."""
    started = since if since is not None else time.time() - 600
    deadline = time.time() + timeout
    while True:
        found = (_graph_find(recipient, subject_contains, started) if READER == "graph"
                 else _mailpit_find(recipient, subject_contains))  # fmt: skip
        if found is not None:
            return found
        if time.time() >= deadline:
            raise TimeoutError(f"no mail for {recipient} ({subject_contains!r}) in the {READER} reader")
        time.sleep(2)
