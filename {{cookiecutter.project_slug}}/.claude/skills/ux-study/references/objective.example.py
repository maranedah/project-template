"""Objective checks for a project's core tasks. Copy to tools/ux_study/objective.py.

The harness calls check() when a session finishes. Return {task_id: bool}, plus any extra
keys worth keeping as evidence. It reads the final state, so a later task can undo an
earlier one: mention that when reporting these numbers.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path


def fetch(url: str):
    with urllib.request.urlopen(url, timeout=10) as res:
        return json.loads(res.read())


def check(backend_url: str, downloads: Path) -> dict:
    customers = fetch(f"{backend_url}/api/customers")
    invoices = fetch(f"{backend_url}/api/invoices")
    return {
        "T1": any(c["name"] == "Test Customer" for c in customers),
        "T2": any(len(i["lines"]) >= 2 for i in invoices),
        "T3": any(downloads.iterdir()),
    }
