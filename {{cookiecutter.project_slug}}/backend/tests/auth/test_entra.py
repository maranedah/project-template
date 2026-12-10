"""Entra ID sign-in: the real adapter and routes against the fake IdP."""

import unittest

from app.domain.auth import IdentityRejectedError
from app.domain.identity import AuthMethod, SignInOutcome
from app.infrastructure.auth.entra import EntraProvider
from tests.auth.oidc_support import FakeTransport, browser_flow, build_oidc_app, load_fake
from tests.auth.support import make_harness

AUTHORITY = "http://fake-oidc:9100/entra/fake-tenant/v2.0"


def provider(fake, tenant: str = "fake-tenant") -> EntraProvider:  # noqa: ANN001
    return EntraProvider(
        authority=AUTHORITY, client_id="cid", client_secret="x", tenant_id=tenant,
        transport=FakeTransport(fake),
    )  # fmt: skip


class EntraFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = load_fake()
        self.h = make_harness()
        self.h.auth.create_user(
            email="ana@example.com", name="Ana", auth_method=AuthMethod.ENTRA, role_names=("viewer",)
        )
        self.client, self.oidc = build_oidc_app(self.h, {"entra": provider(self.fake)})

    def test_providers_endpoint_lists_entra(self) -> None:
        self.assertEqual(self.client.get("/api/auth/providers").json()["entra"], True)

    def test_sign_in_matches_the_account_by_email_and_opens_a_session(self) -> None:
        location = browser_flow(self.client, self.fake, "entra", {"email": "Ana@Example.com", "action": "continue"}, next_path="/items")
        self.assertEqual(location, "http://app.test/items")
        me = self.client.get("/api/auth/me").json()
        self.assertEqual((me["email"], me["auth_method"]), ("ana@example.com", "entra"))
        self.assertEqual(self.h.events.events[-1].outcome, SignInOutcome.SUCCESS)

    def test_unknown_email_is_rejected_and_never_creates_an_account(self) -> None:
        location = browser_flow(self.client, self.fake, "entra", {"email": "nobody@example.com", "action": "continue"})
        self.assertEqual(location, "http://app.test/?auth_error=account_not_registered")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertIsNone(self.h.users.get_by_email("nobody@example.com"))
        self.assertEqual(self.h.events.events[-1].outcome, SignInOutcome.UNKNOWN_USER)

    def test_password_accounts_cannot_use_entra(self) -> None:
        self.h.add_user("pw@example.com")
        location = browser_flow(self.client, self.fake, "entra", {"email": "pw@example.com", "action": "continue"})
        self.assertTrue(location.endswith("auth_error=wrong_method"))

    def test_cancel_returns_to_the_app(self) -> None:
        location = browser_flow(self.client, self.fake, "entra", {"action": "cancel"})
        self.assertTrue(location.endswith("auth_error=oidc_cancelled"))

    def test_callback_without_the_state_cookie_is_refused(self) -> None:
        response = self.client.get("/api/auth/entra/callback?code=abc&state=forged")
        self.assertTrue(response.headers["location"].endswith("auth_error=oidc_state"))

    def test_unknown_provider_is_404(self) -> None:
        self.assertEqual(self.client.get("/api/auth/claveunica/start").status_code, 404)


class EntraVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = load_fake()

    def code(self, nonce: str) -> str:
        url = provider(self.fake).authorization_url(redirect_uri="http://app.test/cb", state="s", nonce=nonce)
        self.assertTrue(url.startswith("http://localhost:9100/entra/fake-tenant/oauth2/v2.0/authorize?"))
        path = url.removeprefix("http://localhost:9100")
        approve = self.fake.post(
            path.split("?")[0],
            data={"redirect_uri": "http://app.test/cb", "state": "s", "client_id": "cid", "nonce": nonce,
                  "email": "ana@example.com", "action": "continue"},
        )  # fmt: skip
        return approve.headers["location"].split("code=")[1].split("&")[0]

    def test_identity_is_verified(self) -> None:
        identity = provider(self.fake).identify(
            code=self.code("n1"), redirect_uri="http://app.test/cb", state="s", nonce="n1"
        )
        self.assertEqual((identity.email, identity.run), ("ana@example.com", None))

    def test_wrong_nonce_is_rejected(self) -> None:
        with self.assertRaises(IdentityRejectedError):
            provider(self.fake).identify(code=self.code("n1"), redirect_uri="http://app.test/cb", state="s", nonce="other")

    def test_other_tenant_is_rejected(self) -> None:
        with self.assertRaises(IdentityRejectedError) as ctx:
            provider(self.fake, tenant="another").identify(
                code=self.code("n1"), redirect_uri="http://app.test/cb", state="s", nonce="n1"
            )
        self.assertIn("tenant_mismatch", str(ctx.exception))

    def test_code_is_single_use_and_bound_to_the_redirect_uri(self) -> None:
        code = self.code("n1")
        with self.assertRaises(IdentityRejectedError):
            provider(self.fake).identify(code=code, redirect_uri="http://elsewhere/cb", state="s", nonce="n1")
        with self.assertRaises(IdentityRejectedError):  # the failed attempt consumed it
            provider(self.fake).identify(code=code, redirect_uri="http://app.test/cb", state="s", nonce="n1")


if __name__ == "__main__":
    unittest.main()
