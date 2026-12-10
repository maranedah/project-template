"""Login page object + the sign-in helper every authenticated test uses."""

from __future__ import annotations

import time

from pages.base_page import BasePage
from selenium.common.exceptions import TimeoutException, WebDriverException


def get_with_retry(driver, url: str, attempts: int = 4) -> None:  # noqa: ANN001
    """`driver.get` that survives a transient network error (a container still starting)."""
    for attempt in range(attempts):
        try:
            driver.get(url)
            return
        except WebDriverException:
            if attempt == attempts - 1:
                raise
            time.sleep(1.5)


class LoginPage(BasePage):
    def open(self, base_url: str) -> None:
        get_with_retry(self.driver, base_url)
        self.visible("login-form")

    def sign_in(self, email: str, password: str) -> None:
        self.visible("login-email").send_keys(email)
        self.visible("login-password").send_keys(password)
        self.visible("login-submit").click()

    def error_text(self) -> str:
        return self.visible("login-error").text

    def sign_in_if_needed(self, email: str, password: str) -> None:
        """Land on the app: signs in when the login page shows up first."""
        try:
            self.visible("login-form", timeout=4)
        except TimeoutException:
            return  # already signed in (or auth is off)
        self.sign_in(email, password)
