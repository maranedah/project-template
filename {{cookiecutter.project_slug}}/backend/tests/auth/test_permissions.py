"""The migration seed and the domain catalog must say the same thing."""

import importlib.util
import unittest
from pathlib import Path

from app.domain.permissions import DEFAULT_ROLES, PERMISSIONS

MIGRATION = Path(__file__).resolve().parents[2] / "db" / "migrations" / "versions" / "0004_auth.py"


class SeedTests(unittest.TestCase):
    def test_migration_seed_matches_domain_catalog(self) -> None:
        spec = importlib.util.spec_from_file_location("migration_0004", MIGRATION)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.PERMISSIONS, [(p.code, p.description) for p in PERMISSIONS])
        self.assertEqual(
            module.ROLES, [(r.name, r.description, list(r.permissions)) for r in DEFAULT_ROLES]
        )

    def test_default_roles_only_use_known_codes(self) -> None:
        known = {p.code for p in PERMISSIONS}
        for role in DEFAULT_ROLES:
            self.assertLessEqual(set(role.permissions), known, role.name)


if __name__ == "__main__":
    unittest.main()
