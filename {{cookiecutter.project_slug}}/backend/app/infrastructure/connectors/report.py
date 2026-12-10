"""Report used by `python -m app.verify_integrations`: one line per check, no secrets."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Report:
    failures: int = 0

    def line(self, status: str, integration: str, text: str) -> None:
        """status: OK | WARN | FAIL | SKIPPED. Never print a secret in `text`."""
        if status == "FAIL":
            self.failures += 1
        print(f"[{status:<7}] {integration:<11} {text}", flush=True)
