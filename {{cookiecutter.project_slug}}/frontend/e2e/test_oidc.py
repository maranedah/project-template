"""Sign-in through the fake identity provider (service fake-oidc, APP_OIDC_FAKE_PORT).

Skipped unless the backend reports the provider as enabled: set its client id in .env (see
the "fake:" lines of .env.example) and restart the backend. The test creates its own
account through the admin API and disables it afterwards.
"""

import json
import random
import unittest
import urllib.request
import uuid
from http.cookiejar import CookieJar

from conftest import ADMIN_EMAIL, ADMIN_PASSWORD, BASE_URL, build_driver
from pages.login_page import LoginPage


class AdminApi:
    """The admin REST API with a cookie session (urllib only, no extra dependency)."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def call(self, method: str, path: str, body: dict | None = None):  # noqa: ANN201
        request = urllib.request.Request(
            BASE_URL + path, method=method, data=json.dumps(body).encode() if body else None,
            headers={"Content-Type": "application/json"},
        )  # fmt: skip
        with self._opener.open(request, timeout=15) as response:
            payload = response.read()
        return json.loads(payload) if payload else None

    def sign_in_admin(self) -> None:
        self.call("POST", "/api/auth/login", {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})


def providers() -> dict[str, bool]:
    try:
        return AdminApi().call("GET", "/api/auth/providers")
    except OSError:
        return {}


def run_with_check_digit(body: int) -> str:
    total, factor = 0, 2
    for digit in reversed(str(body)):
        total += int(digit) * factor
        factor = 2 if factor == 7 else factor + 1
    rest = 11 - total % 11
    return f"{body}-{'0' if rest == 11 else 'K' if rest == 10 else rest}"


class _Base(unittest.TestCase):
    provider = ""

    def setUp(self) -> None:
        if not providers().get(self.provider):
            self.skipTest(f"{self.provider} sign-in is not enabled on this stack")
        self.api = AdminApi()
        self.api.sign_in_admin()
        self.driver = build_driver()
        self.addCleanup(self.driver.quit)
        self.login = LoginPage(self.driver)

    def make_user(self, **fields) -> dict:  # noqa: ANN003
        user = self.api.call("POST", "/api/users", {"roles": ["viewer"], **fields})
        self.addCleanup(self.api.call, "PATCH", f"/api/users/{user['id']}", {"status": "disabled"})
        return user


class EntraSignInTests(_Base):
    provider = "entra"

    def test_sign_in_through_the_fake_idp_matches_the_account_by_email(self) -> None:
        email = f"e2e-{uuid.uuid4().hex[:8]}@example.com"
        self.make_user(email=email, name="Persona Entra", auth_method="entra")
        self.login.open(BASE_URL)
        self.login.visible("login-entra").click()
        self.login.visible("idp-id").send_keys(email)
        self.login.visible("idp-continue").click()
        self.assertEqual(self.login.visible("user-name").text, "Persona Entra")
        self.login.screenshot("entra-signed-in")

    def test_unknown_account_comes_back_with_a_message(self) -> None:
        self.login.open(BASE_URL)
        self.login.visible("login-entra").click()
        self.login.visible("idp-id").send_keys(f"nobody-{uuid.uuid4().hex[:6]}@example.com")
        self.login.visible("idp-continue").click()
        self.assertIn("No hay una cuenta", self.login.visible("login-error").text)


class GoogleSignInTests(_Base):
    provider = "google"

    def test_sign_in_through_the_fake_idp_matches_the_account_by_email(self) -> None:
        email = f"e2e-{uuid.uuid4().hex[:8]}@example.com"
        self.make_user(email=email, name="Persona Google", auth_method="google")
        self.login.open(BASE_URL)
        self.login.visible("login-google").click()
        self.login.visible("idp-id").send_keys(email)
        self.login.visible("idp-continue").click()
        self.assertEqual(self.login.visible("user-name").text, "Persona Google")
        self.login.screenshot("google-signed-in")

    def test_unverified_email_is_refused_with_a_message(self) -> None:
        self.login.open(BASE_URL)
        self.login.visible("login-google").click()
        self.login.visible("idp-id").send_keys(f"unverified.{uuid.uuid4().hex[:6]}@example.com")
        self.login.visible("idp-continue").click()
        self.assertTrue(self.login.visible("login-error").text)


class ClaveUnicaSignInTests(_Base):
    provider = "claveunica"

    def test_sign_in_matches_the_account_by_run_and_sign_out_goes_through_the_logout(self) -> None:
        run = run_with_check_digit(random.randint(10_000_000, 30_000_000))
        self.make_user(email=f"cu-{uuid.uuid4().hex[:8]}@example.com", name="Persona CU", auth_method="claveunica", run=run)
        self.login.open(BASE_URL)
        self.login.visible("login-claveunica").click()
        self.login.visible("idp-id").send_keys(run)
        self.login.visible("idp-clave").send_keys("testing")
        self.login.visible("idp-continue").click()
        self.assertEqual(self.login.visible("user-name").text, "Persona CU")
        self.login.visible("logout").click()
        self.login.visible("login-form")  # back from the ClaveÚnica logout redirect


if __name__ == "__main__":
    unittest.main()
