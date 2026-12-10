"""verify_integrations mail check against the in-memory backend."""

import argparse
import contextlib
import io
import unittest

from app.infrastructure.connectors.report import Report
from app.infrastructure.mail import check
from app.settings import Settings


def run(**settings: object) -> tuple[Report, str]:
    parser = argparse.ArgumentParser()
    check.add_arguments(parser)
    args = parser.parse_args(["--send-to", "x@example.com"])
    report, out = Report(), io.StringIO()
    with contextlib.redirect_stdout(out):
        check.check(Settings(**settings), report, args)  # type: ignore[arg-type]
    return report, out.getvalue()


class CheckTests(unittest.TestCase):
    def test_unknown_backend_fails(self) -> None:
        report, out = run(mail_backend="carrier-pigeon")
        self.assertEqual(report.failures, 1)
        self.assertIn("carrier-pigeon", out)

    def test_memory_backend_is_skipped(self) -> None:
        report, out = run(mail_backend="memory")
        self.assertEqual(report.failures, 0)
        self.assertIn("SKIPPED", out)

    def test_unreachable_smtp_fails_without_a_traceback(self) -> None:
        report, _ = run(mail_backend="smtp", smtp_host="127.0.0.1", smtp_port=1)
        self.assertEqual(report.failures, 1)

    def test_user_without_password_fails(self) -> None:
        report, out = run(mail_backend="smtp", smtp_user="u")
        self.assertEqual(report.failures, 1)
        self.assertNotIn("password=", out)


if __name__ == "__main__":
    unittest.main()
