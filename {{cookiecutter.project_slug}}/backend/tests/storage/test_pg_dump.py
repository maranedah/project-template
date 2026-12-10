"""pg_dump adapter: the command line, secrets and error translation (no pg_dump needed)."""

import subprocess
import unittest
from pathlib import Path
from unittest import mock

from app.domain.errors import ConnectorError
from app.infrastructure.storage.pg_dump import PgDumpDumper

URL = "postgresql+psycopg://app:s3cret@db:5432/appdb"


def _done(code: int = 0, err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout="", stderr=err)


class PgDumpTests(unittest.TestCase):
    def test_password_goes_in_the_environment_not_the_command(self) -> None:
        with mock.patch("subprocess.run", return_value=_done()) as run:
            PgDumpDumper(URL).dump(Path("/tmp/x.dump"))
        dump_call = run.call_args_list[0]
        cmd = dump_call.args[0]
        self.assertEqual(cmd[0], "pg_dump")
        self.assertNotIn("s3cret", " ".join(cmd))
        self.assertEqual(dump_call.kwargs["env"]["PGPASSWORD"], "s3cret")
        self.assertIn("appdb", cmd)
        self.assertEqual(run.call_args_list[1].args[0][0], "pg_restore")

    def test_pg_dump_failure_is_a_connector_error(self) -> None:
        with (
            mock.patch("subprocess.run", return_value=_done(1, "boom")),
            self.assertRaises(ConnectorError),
        ):
            PgDumpDumper(URL).dump(Path("/tmp/x.dump"))

    def test_missing_binary_is_a_connector_error(self) -> None:
        with (
            mock.patch("subprocess.run", side_effect=FileNotFoundError("pg_dump")),
            self.assertRaises(ConnectorError),
        ):
            PgDumpDumper(URL).dump(Path("/tmp/x.dump"))


if __name__ == "__main__":
    unittest.main()
