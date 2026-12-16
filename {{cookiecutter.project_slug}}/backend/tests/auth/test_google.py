"""Google sign-in: the real adapter and routes against the fake IdP."""

import unittest
from collections.abc import Iterable

from app.domain.auth import IdentityRejectedError
from app.domain.identity import AuthMethod, SignInOutcome
from app.infrastructure.auth.google import GoogleProvider
from tests.auth.oidc_support import FakeTransport, browser_flow, build_oidc_app, load_fake
from tests.auth.support import make_harness

ISSUER = "http://fake-oidc:9100/google"
CB = "http://app.test/cb"


def provider(fake, domains: Iterable[str] = ()) -> GoogleProvider:
    return GoogleProvider(
        client_id="cid", client_secret="x", issuer=ISSUER, allowed_domains=domains,
        transport=FakeTransport(fake),
    )  # fmt: skip


class GoogleFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = load_fake()
        self.h = make_harness()
        self.h.auth.create_user(
            email="ana@example.com", name="Ana", auth_method=AuthMethod.GOOGLE, role_names=("viewer",)
        )
        self.client, self.oidc = build_oidc_app(self.h, {"google": provider(self.fake)})

    def test_providers_endpoint_lists_google(self) -> None:
        self.assertEqual(self.client.get("/api/auth/providers").json()["google"], True)

    def test_sign_in_matches_the_account_by_email_and_opens_a_session(self) -> None:
        location = browser_flow(self.client, self.fake, "google", {"email": "Ana@Example.com", "action": "continue"}, next_path="/items")
        self.assertEqual(location, "http://app.test/items")
        me = self.client.get("/api/auth/me").json()
        self.assertEqual((me["email"], me["auth_method"]), ("ana@example.com", "google"))
        self.assertEqual(self.h.events.events[-1].outcome, SignInOutcome.SUCCESS)

    def test_unknown_email_is_rejected_and_never_creates_an_account(self) -> None:
        location = browser_flow(self.client, self.fake, "google", {"email": "nobody@example.com", "action": "continue"})
        self.assertEqual(location, "http://app.test/?auth_error=account_not_registered")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertIsNone(self.h.users.get_by_email("nobody@example.com"))
        self.assertEqual(self.h.events.events[-1].outcome, SignInOutcome.UNKNOWN_USER)

    def test_unverified_email_never_opens_a_session(self) -> None:
        self.h.auth.create_user(email="unverified.ana@example.com", name="U", auth_method=AuthMethod.GOOGLE)
        location = browser_flow(self.client, self.fake, "google", {"email": "unverified.ana@example.com", "action": "continue"})
        self.assertTrue(location.endswith("auth_error=oidc_token_invalid"))
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.h.events.events[-1].outcome, SignInOutcome.IDENTITY_REJECTED)

    def test_password_accounts_cannot_use_google(self) -> None:
        self.h.add_user("pw@example.com")
        location = browser_flow(self.client, self.fake, "google", {"email": "pw@example.com", "action": "continue"})
        self.assertTrue(location.endswith("auth_error=wrong_method"))

    def test_cancel_returns_to_the_app(self) -> None:
        location = browser_flow(self.client, self.fake, "google", {"action": "cancel"})
        self.assertTrue(location.endswith("auth_error=oidc_cancelled"))

    def test_callback_without_the_state_cookie_is_refused(self) -> None:
        response = self.client.get("/api/auth/google/callback?code=abc&state=forged")
        self.assertTrue(response.headers["location"].endswith("auth_error=oidc_state"))


class GoogleVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = load_fake()

    def code(self, nonce: str, email: str = "ana@example.com") -> str:
        url = provider(self.fake).authorization_url(redirect_uri=CB, state="s", nonce=nonce)
        self.assertTrue(url.startswith("http://localhost:9100/google/o/oauth2/v2/auth?"))
        approve = self.fake.post(
            "/google/o/oauth2/v2/auth",
            data={"redirect_uri": CB, "state": "s", "client_id": "cid", "nonce": nonce,
                  "email": email, "action": "continue"},
        )  # fmt: skip
        return approve.headers["location"].split("code=")[1].split("&")[0]

    def test_identity_is_verified(self) -> None:
        identity = provider(self.fake).identify(code=self.code("n1"), redirect_uri=CB, state="s", nonce="n1")
        self.assertEqual((identity.provider, identity.email, identity.run), ("google", "ana@example.com", None))

    def test_wrong_nonce_is_rejected(self) -> None:
        with self.assertRaises(IdentityRejectedError):
            provider(self.fake).identify(code=self.code("n1"), redirect_uri=CB, state="s", nonce="other")

    def test_unverified_email_is_rejected(self) -> None:
        with self.assertRaises(IdentityRejectedError) as ctx:
            provider(self.fake).identify(
                code=self.code("n1", "unverified.ana@example.com"), redirect_uri=CB, state="s", nonce="n1"
            )
        self.assertIn("email_not_verified", str(ctx.exception))

    def test_allowed_domain_list_is_enforced_on_the_hd_claim(self) -> None:
        identity = provider(self.fake, ["Example.com"]).identify(
            code=self.code("n1"), redirect_uri=CB, state="s", nonce="n1"
        )
        self.assertEqual(identity.email, "ana@example.com")
        with self.assertRaises(IdentityRejectedError) as ctx:
            provider(self.fake, ["corp.cl"]).identify(code=self.code("n2"), redirect_uri=CB, state="s", nonce="n2")
        self.assertIn("domain_not_allowed", str(ctx.exception))

    def test_personal_account_without_hd_is_refused_when_a_domain_list_is_set(self) -> None:
        with self.assertRaises(IdentityRejectedError):
            provider(self.fake, ["gmail.com"]).identify(
                code=self.code("n1", "ana@gmail.com"), redirect_uri=CB, state="s", nonce="n1"
            )

    def test_single_domain_adds_the_hd_hint(self) -> None:
        url = provider(self.fake, ["example.com"]).authorization_url(redirect_uri=CB, state="s", nonce="n")
        self.assertIn("hd=example.com", url)
        self.assertNotIn("hd=", provider(self.fake).authorization_url(redirect_uri=CB, state="s", nonce="n"))

    def test_code_is_single_use_and_bound_to_the_redirect_uri(self) -> None:
        code = self.code("n1")
        with self.assertRaises(IdentityRejectedError):
            provider(self.fake).identify(code=code, redirect_uri="http://elsewhere/cb", state="s", nonce="n1")
        with self.assertRaises(IdentityRejectedError):  # the failed attempt consumed it
            provider(self.fake).identify(code=code, redirect_uri=CB, state="s", nonce="n1")


if __name__ == "__main__":
    unittest.main()
