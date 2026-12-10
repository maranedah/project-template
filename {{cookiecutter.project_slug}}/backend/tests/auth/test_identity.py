import unittest
from datetime import UTC, datetime, timedelta

from app.domain.identity import (
    User,
    normalize_email,
    normalize_run,
    run_from_rol_unico,
    validate_password,
)
from app.domain.models import ValidationError

NOW = datetime(2030, 1, 1, tzinfo=UTC)


class RunTests(unittest.TestCase):
    def test_valid_runs_normalize(self) -> None:
        self.assertEqual(normalize_run("12.345.678-5"), "12345678-5")
        self.assertEqual(normalize_run("44444444-4"), "44444444-4")
        self.assertEqual(normalize_run("1.000.005-k"), "1000005-K")

    def test_bad_check_digit_is_rejected(self) -> None:
        self.assertIsNone(normalize_run("12345678-9"))
        self.assertIsNone(normalize_run("abc"))
        self.assertIsNone(normalize_run("0-0"))

    def test_rol_unico(self) -> None:
        self.assertEqual(run_from_rol_unico(44444444, "4"), "44444444-4")
        self.assertEqual(run_from_rol_unico("44444444", "4"), "44444444-4")
        self.assertIsNone(run_from_rol_unico(44444444, "5"))
        self.assertIsNone(run_from_rol_unico(None, "4"))
        self.assertIsNone(run_from_rol_unico(True, "4"))


class ValidationTests(unittest.TestCase):
    def test_email(self) -> None:
        self.assertEqual(normalize_email("  A@B.cl "), "a@b.cl")
        with self.assertRaises(ValidationError):
            normalize_email("nope")

    def test_password_length(self) -> None:
        with self.assertRaises(ValidationError):
            validate_password("short")
        validate_password("long enough password")


class LockoutTests(unittest.TestCase):
    def setUp(self) -> None:
        self.user = User(id=1, email="a@b.cl", name="A")

    def test_locks_at_max_attempts(self) -> None:
        user = self.user
        for _ in range(2):
            user = user.after_failure(NOW, max_attempts=3, lock_for=timedelta(minutes=15))
            self.assertFalse(user.is_locked(NOW))
        user = user.after_failure(NOW, max_attempts=3, lock_for=timedelta(minutes=15))
        self.assertTrue(user.is_locked(NOW))
        self.assertEqual(user.minutes_until_unlock(NOW), 15)

    def test_lock_expires_and_count_restarts(self) -> None:
        user = self.user
        for _ in range(3):
            user = user.after_failure(NOW, max_attempts=3, lock_for=timedelta(minutes=15))
        later = NOW + timedelta(minutes=16)
        self.assertFalse(user.is_locked(later))
        again = user.after_failure(later, max_attempts=3, lock_for=timedelta(minutes=15))
        self.assertEqual(again.failed_attempts, 1)
        self.assertFalse(again.is_locked(later))

    def test_success_clears(self) -> None:
        failed = self.user.after_failure(NOW, max_attempts=3, lock_for=timedelta(minutes=1))
        ok = failed.after_success(NOW)
        self.assertEqual((ok.failed_attempts, ok.locked_until, ok.last_sign_in_at), (0, None, NOW))


if __name__ == "__main__":
    unittest.main()
