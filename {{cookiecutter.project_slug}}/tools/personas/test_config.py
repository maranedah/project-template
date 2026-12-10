"""Offline tests of the persona harness settings (stdlib only): `python3 -I -m unittest discover -s tools/personas`."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import config


class CargarTest(unittest.TestCase):
    def test_defaults_are_project_agnostic(self) -> None:
        c = config.cargar({"PERSONA_BASE": "http://x:1/"}, Path("/nonexistent/.env"))
        self.assertEqual(c.base, "http://x:1")
        self.assertEqual(c.dir, Path("/tmp/pgm-personas"))
        self.assertEqual(c.lock, Path("/tmp/pgm-browser.lock"))
        self.assertEqual(c.listo, '[data-view-ready="true"]')
        self.assertEqual(c.contenedores, ())

    def test_env_overrides_namespace_and_lists(self) -> None:
        c = config.cargar({"PERSONA_NAMESPACE": "acme", "PERSONA_CONTAINERS": "a-1, b-1",
                           "PERSONA_BASE": "http://x"}, Path("/nonexistent/.env"))
        self.assertEqual(c.dir, Path("/tmp/acme-personas"))
        self.assertEqual(c.contenedores, ("a-1", "b-1"))

    def test_dotenv_read_and_env_wins(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / ".env"
            f.write_text("# c\nOTHER=1\nPERSONA_PASSWORD='s3'\nPERSONA_BASE=http://a\n")
            self.assertEqual(config.leer_dotenv(f), {"PERSONA_PASSWORD": "s3", "PERSONA_BASE": "http://a"})
            c = config.cargar({"PERSONA_BASE": "http://b"}, f)
            self.assertEqual((c.clave, c.base), ("s3", "http://b"))

    def test_missing_dotenv_is_empty(self) -> None:
        self.assertEqual(config.leer_dotenv(Path("/nonexistent/.env")), {})


class OlaEjemploTest(unittest.TestCase):
    def test_example_wave_is_valid(self) -> None:
        import json
        ola = json.loads((config.AQUI / "wave.example.json").read_text())
        self.assertTrue(ola["usuarios"])
        for s in ola["jornada"]:
            self.assertIn("paso", s)
            self.assertIn("op", s)


if __name__ == "__main__":
    unittest.main()
