from __future__ import annotations

{% if cookiecutter.auth == "password" -%}
from conftest import ADMIN_EMAIL, ADMIN_PASSWORD
from pages.base_page import BasePage
from pages.login_page import LoginPage, get_with_retry
{% else -%}
from pages.base_page import BasePage
{% endif %}


class HomePage(BasePage):
    def open(self, base_url: str) -> None:
{%- if cookiecutter.auth == "password" %}
        get_with_retry(self.driver, base_url)
        LoginPage(self.driver).sign_in_if_needed(ADMIN_EMAIL, ADMIN_PASSWORD)
{%- else %}
        self.driver.get(base_url)
{%- endif %}
        self.visible("item-form")

    def add_item(self, name: str) -> None:
        self.visible("item-name").send_keys(name)
        self.visible("item-submit").click()

    def item_names(self) -> list[str]:
        rows = self.driver.find_elements("css selector", "[data-testid='item-row']")
        return [row.text for row in rows]

    def wait_for_item(self, name: str) -> None:
        self.wait_until(lambda: any(name in text for text in self.item_names()))

    def error_text(self) -> str:
        return self.visible("item-error").text
