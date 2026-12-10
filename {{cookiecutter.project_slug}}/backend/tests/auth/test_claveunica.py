"""ClaveÚnica sign-in: RUN-keyed, no auto-create, mandatory logout. Real adapter vs the fake."""

import unittest

from app.domain.identity import AuthMethod, SignInOutcome
from app.infrastructure.auth.claveunica import ClaveUnicaProvider
from tests.auth.oidc_support import FakeTransport, browser_flow, build_oidc_app, load_fake
from tests.auth.support import make_harness

LOGOUT = "http://localhost:9100/claveunica/api/v1/accounts/app/logout?redirect="


class ClaveUnicaFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = load_fake()
        self.h = make_harness()
        self.h.auth.create_user(
            email="rosa@example.com", name="Rosa", auth_method=AuthMethod.CLAVEUNICA,
            run="44.444.444-4", role_names=("viewer",),
        )  # fmt: skip
        provider = ClaveUnicaProvider(
            base_url="http://fake-oidc:9100/claveunica", public_base_url="http://localhost:9100/claveunica",
            client_id="cid", client_secret="x", transport=FakeTransport(self.fake),
        )  # fmt: skip
        self.client, _ = build_oidc_app(self.h, {"claveunica": provider})

    def logouts(self) -> int:
        return self.fake.get("/claveunica/_state").json()["logouts"]

    def test_the_account_is_matched_by_run_and_logout_is_offered_on_sign_out(self) -> None:
        location = browser_flow(self.client, self.fake, "claveunica", {"run": "44.444.444-4", "clave": "testing", "action": "continue"})
        self.assertEqual(location, "http://app.test/")
        me = self.client.get("/api/auth/me").json()
        self.assertEqual((me["email"], me["auth_method"]), ("rosa@example.com", "claveunica"))
        out = self.client.post("/api/auth/logout").json()
        self.assertTrue(out["logout_url"].startswith(LOGOUT))

    def test_a_run_without_an_account_is_rejected_through_the_claveunica_logout(self) -> None:
        location = browser_flow(self.client, self.fake, "claveunica", {"run": "55.555.555-5", "clave": "x", "action": "continue"})
        self.assertTrue(location.startswith(LOGOUT), location)
        self.assertIn("auth_error%3Daccount_not_registered", location)
        followed = self.fake.get(location.removeprefix("http://localhost:9100"))
        self.assertEqual(followed.status_code, 302)
        self.assertTrue(followed.headers["location"].endswith("/?auth_error=account_not_registered"))
        self.assertEqual(self.logouts(), 1)
        self.assertIsNone(self.h.users.get_by_run("55555555-5"))  # never auto-created
        self.assertEqual(self.h.events.events[-1].outcome, SignInOutcome.UNKNOWN_USER)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_cancel_also_goes_through_the_logout(self) -> None:
        location = browser_flow(self.client, self.fake, "claveunica", {"action": "cancel"})
        self.assertTrue(location.startswith(LOGOUT))

    def test_invalid_state_goes_through_the_logout_too(self) -> None:
        response = self.client.get("/api/auth/claveunica/callback?code=a&state=b")
        self.assertTrue(response.headers["location"].startswith(LOGOUT))

    def test_the_fake_refuses_a_run_with_a_bad_check_digit(self) -> None:
        start = self.client.get("/api/auth/claveunica/start")
        path = start.headers["location"].removeprefix("http://localhost:9100")
        page = self.fake.post(
            path.split("?")[0],
            data={"redirect_uri": "http://app.test/cb", "state": "s", "client_id": "cid", "run": "44444444-5", "clave": "x"},
        )
        self.assertEqual(page.status_code, 400)

    def test_email_accounts_cannot_sign_in_with_claveunica(self) -> None:
        self.h.auth.create_user(
            email="other@example.com", name="O", auth_method=AuthMethod.ENTRA, run="55.555.555-5"
        )
        location = browser_flow(self.client, self.fake, "claveunica", {"run": "55.555.555-5", "clave": "x", "action": "continue"})
        self.assertIn("auth_error%3Dwrong_method", location)


if __name__ == "__main__":
    unittest.main()
