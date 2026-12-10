"""Password sign-in end to end. Needs an administrator: `make create-admin
ADMIN_EMAIL=$E2E_ADMIN_EMAIL ADMIN_PASSWORD=$E2E_ADMIN_PASSWORD` (make verify does it)."""

import unittest

from conftest import ADMIN_EMAIL, ADMIN_PASSWORD, BASE_URL, build_driver
from pages.home_page import HomePage
from pages.login_page import LoginPage


class PasswordSignInTests(unittest.TestCase):
    def setUp(self) -> None:
        self.driver = build_driver()
        self.addCleanup(self.driver.quit)
        self.login = LoginPage(self.driver)

    def test_anonymous_visit_shows_the_login_page_not_the_items(self) -> None:
        self.login.open(BASE_URL)
        self.assertEqual(self.driver.find_elements("css selector", "[data-testid='item-form']"), [])
        self.login.screenshot("login-page")

    def test_wrong_password_shows_an_error_and_stays_on_the_login_page(self) -> None:
        self.login.open(BASE_URL)
        self.login.sign_in(ADMIN_EMAIL, "definitely-not-the-password")
        self.assertIn("incorrectos", self.login.error_text())
        self.login.screenshot("login-wrong-password")

    def test_sign_in_shows_the_app_and_sign_out_returns_to_login(self) -> None:
        self.login.open(BASE_URL)
        self.login.sign_in(ADMIN_EMAIL, ADMIN_PASSWORD)
        home = HomePage(self.driver)
        home.visible("item-form")
        home.visible("user-menu")
        home.screenshot("signed-in")
        home.visible("logout").click()
        home.visible("login-form")
        # The session is really gone: reloading does not bring the app back.
        self.driver.refresh()
        home.visible("login-form")

    def test_forgot_password_answers_the_same_for_any_address(self) -> None:
        self.login.open(BASE_URL)
        self.login.visible("login-forgot").click()
        self.login.visible("forgot-email").send_keys("nobody-here@example.com")
        self.login.visible("forgot-submit").click()
        self.assertIn("Si el correo tiene una cuenta", self.login.visible("forgot-sent").text)


if __name__ == "__main__":
    unittest.main()
