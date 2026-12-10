import unittest

from app.application.item_service import ItemService
from tests.auth.support import ADMIN_EMAIL, ADMIN_PASSWORD, PASSWORD, build_app, sign_in_as_admin


class SessionApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client, self.h = build_app()

    def login(self, email: str, password: str) -> object:
        return self.client.post("/api/auth/login", json={"email": email, "password": password})

    def test_login_sets_httponly_cookie_and_me_works(self) -> None:
        sign_in_as_admin(self.client, self.h)
        cookie = self.client.cookies.get("session")
        self.assertTrue(cookie)
        me = self.client.get("/api/auth/me").json()
        self.assertEqual(me["email"], ADMIN_EMAIL)
        self.assertIn("admin", me["roles"])

    def test_cookie_flags(self) -> None:
        self.h.auth.create_admin(ADMIN_EMAIL, "Admin", ADMIN_PASSWORD)
        response = self.login(ADMIN_EMAIL, ADMIN_PASSWORD)
        header = response.headers["set-cookie"].lower()  # type: ignore[attr-defined]
        self.assertIn("httponly", header)
        self.assertIn("samesite=lax", header)

    def test_me_without_session_is_401_with_code(self) -> None:
        response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"]["code"], "not_authenticated")

    def test_bad_login_is_401_and_locks(self) -> None:
        self.h.add_user("ana@example.com")
        codes = [self.login("ana@example.com", "nope").json()["detail"]["code"] for _ in range(3)]  # type: ignore[attr-defined]
        self.assertEqual(codes, ["invalid_credentials", "invalid_credentials", "account_locked"])

    def test_logout_ends_session(self) -> None:
        sign_in_as_admin(self.client, self.h)
        out = self.client.post("/api/auth/logout")
        self.assertEqual(out.json(), {"logout_url": None})
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_providers_default_to_password_only(self) -> None:
        self.assertEqual(
            self.client.get("/api/auth/providers").json(),
            {"password": True, "entra": False, "claveunica": False},
        )

    def test_password_reset_flow(self) -> None:
        self.h.add_user("ana@example.com")
        self.assertEqual(
            self.client.post("/api/auth/password-reset/request", json={"email": "ana@example.com"}).status_code, 202
        )
        token = self.h.notifier.sent[0].link.split("reset_token=")[1]
        ok = self.client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "brand-new-password"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.login("ana@example.com", "brand-new-password").status_code, 200)  # type: ignore[attr-defined]
        bad = self.client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "brand-new-password"})
        self.assertEqual(bad.status_code, 401)


class PermissionGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client, self.h = build_app()

    def test_admin_endpoints_need_the_right_permission(self) -> None:
        self.assertEqual(self.client.get("/api/users").status_code, 401)
        self.h.add_user("viewer@example.com", roles=("viewer",))
        self.client.post("/api/auth/login", json={"email": "viewer@example.com", "password": PASSWORD})
        self.assertEqual(self.client.get("/api/users").status_code, 403)
        self.assertEqual(self.client.get("/api/sign-ins").json()["detail"]["code"], "permission_denied")

    def test_admin_manages_users_and_roles_over_http(self) -> None:
        sign_in_as_admin(self.client, self.h)
        role = self.client.post("/api/roles", json={"name": "auditor", "permissions": ["signins.view"]})
        self.assertEqual(role.status_code, 201)
        created = self.client.post(
            "/api/users",
            json={"email": "new@example.com", "name": "New", "password": PASSWORD, "roles": ["auditor"]},
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["roles"], ["auditor"])
        patched = self.client.patch(f"/api/users/{created.json()['id']}", json={"status": "disabled"})
        self.assertEqual(patched.json()["status"], "disabled")
        self.assertIn("items.view", [p["code"] for p in self.client.get("/api/permissions").json()])
        events = self.client.get("/api/sign-ins").json()
        self.assertEqual(events[0]["outcome"], "success")
        self.assertEqual(self.client.post("/api/roles", json={"name": "auditor"}).status_code, 409)

    def test_items_routes_are_protected(self) -> None:
        from fastapi.testclient import TestClient

        from app.infrastructure.api.app import create_app
        from app.infrastructure.auth.deps import install
        from app.infrastructure.persistence.repositories import InMemoryItemRepository

        app = create_app(ItemService(InMemoryItemRepository()))
        install(app, self.h.auth)
        client = TestClient(app)
        self.assertEqual(client.get("/api/items").status_code, 401)
        self.h.add_user("viewer@example.com", roles=("viewer",))
        signed = self.h.auth.login("viewer@example.com", PASSWORD)
        client.cookies.set("session", signed.token)
        self.assertEqual(client.get("/api/items").status_code, 200)
        self.assertEqual(client.post("/api/items", json={"name": "x", "source": "api:t"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
