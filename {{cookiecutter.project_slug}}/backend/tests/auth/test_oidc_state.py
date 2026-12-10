import time
import unittest
from unittest import mock

from app.infrastructure.auth.oidc import StateCookie, pack_state, safe_next, unpack_state

SECRET = "s3cret"


class StateCookieTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        value = pack_state(SECRET, StateCookie("entra", "st", "no", "/items"))
        self.assertEqual(unpack_state(SECRET, value, provider="entra"), StateCookie("entra", "st", "no", "/items"))

    def test_bound_to_its_provider(self) -> None:
        value = pack_state(SECRET, StateCookie("entra", "st", "no", None))
        self.assertIsNone(unpack_state(SECRET, value, provider="claveunica"))

    def test_forged_or_foreign_signature_is_rejected(self) -> None:
        value = pack_state(SECRET, StateCookie("entra", "st", "no", None))
        self.assertIsNone(unpack_state("other", value, provider="entra"))
        body, signature = value.rsplit(".", 1)
        self.assertIsNone(unpack_state(SECRET, body + "x." + signature, provider="entra"))
        self.assertIsNone(unpack_state(SECRET, None, provider="entra"))
        self.assertIsNone(unpack_state(SECRET, "garbage", provider="entra"))

    def test_expires(self) -> None:
        value = pack_state(SECRET, StateCookie("entra", "st", "no", None))
        with mock.patch("app.infrastructure.auth.oidc.time.time", return_value=time.time() + 700):
            self.assertIsNone(unpack_state(SECRET, value, provider="entra"))


class SafeNextTests(unittest.TestCase):
    def test_only_same_origin_paths(self) -> None:
        self.assertEqual(safe_next("/items?x=1"), "/items?x=1")
        for bad in (None, "", "items", "//evil.test", "/\\evil", "http://evil.test", "/a\tb", "/api/auth/me", "/login"):
            self.assertIsNone(safe_next(bad), bad)


if __name__ == "__main__":
    unittest.main()
