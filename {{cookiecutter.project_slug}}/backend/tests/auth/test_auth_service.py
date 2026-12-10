import unittest
from datetime import timedelta

from app.application.auth import hash_token
from app.domain.audit import Actor, AuditFilter
from app.domain.errors import AuthenticationError, ConflictError, NotFoundError
from app.domain.identity import AuthMethod, SignInOutcome, UserStatus
from app.domain.models import ValidationError
from app.domain.pagination import PageParams
from app.infrastructure.auth.notifier import ReturnLinkPasswordResetNotifier
from tests.auth.support import PASSWORD, Harness, make_harness


def outcomes(h: Harness) -> list[SignInOutcome]:
    return [e.outcome for e in h.events.events]


class LoginTests(unittest.TestCase):
    def setUp(self) -> None:
        self.h = make_harness(max_attempts=3)
        self.h.add_user("ana@example.com")

    def test_success_opens_session_and_logs_event(self) -> None:
        signed = self.h.auth.login("ANA@example.com", PASSWORD)
        principal = self.h.auth.authenticate(signed.token)
        assert principal is not None
        self.assertEqual(principal.user.email, "ana@example.com")
        self.assertEqual(principal.permissions, frozenset({"items.view"}))
        self.assertEqual(outcomes(self.h), [SignInOutcome.SUCCESS])
        # Only the hash is stored.
        self.assertNotIn(signed.token, {r.token_hash for r in self.h.sessions._sessions.values()})

    def test_wrong_password_and_unknown_user_look_the_same(self) -> None:
        with self.assertRaises(AuthenticationError) as wrong:
            self.h.auth.login("ana@example.com", "nope")
        with self.assertRaises(AuthenticationError) as unknown:
            self.h.auth.login("who@example.com", "nope")
        self.assertEqual(str(wrong.exception), str(unknown.exception))
        self.assertEqual(outcomes(self.h), [SignInOutcome.BAD_PASSWORD, SignInOutcome.UNKNOWN_USER])

    def test_locks_after_max_attempts_then_releases_on_time(self) -> None:
        for _ in range(2):
            with self.assertRaises(AuthenticationError):
                self.h.auth.login("ana@example.com", "nope")
        with self.assertRaises(AuthenticationError) as locked:
            self.h.auth.login("ana@example.com", "nope")
        self.assertEqual(locked.exception.code, "account_locked")
        # Even the right password is refused while locked.
        with self.assertRaises(AuthenticationError) as still:
            self.h.auth.login("ana@example.com", PASSWORD)
        self.assertEqual(still.exception.code, "account_locked")
        self.h.clock.advance(timedelta(minutes=16))
        self.assertTrue(self.h.auth.login("ana@example.com", PASSWORD).token)

    def test_admin_can_unlock(self) -> None:
        user = self.h.users.get_by_email("ana@example.com")
        assert user and user.id
        for _ in range(3):
            with self.assertRaises(AuthenticationError):
                self.h.auth.login("ana@example.com", "nope")
        self.h.auth.update_user(user.id, unlock=True)
        self.assertTrue(self.h.auth.login("ana@example.com", PASSWORD).token)

    def test_disabled_account_is_refused_and_sessions_die(self) -> None:
        user = self.h.users.get_by_email("ana@example.com")
        assert user and user.id
        signed = self.h.auth.login("ana@example.com", PASSWORD)
        self.h.auth.update_user(user.id, status=UserStatus.DISABLED)
        self.assertIsNone(self.h.auth.authenticate(signed.token))
        with self.assertRaises(AuthenticationError) as ctx:
            self.h.auth.login("ana@example.com", PASSWORD)
        self.assertEqual(ctx.exception.code, "account_disabled")

    def test_external_accounts_cannot_use_a_password(self) -> None:
        self.h.auth.create_user(email="ext@example.com", name="Ext", auth_method=AuthMethod.ENTRA)
        with self.assertRaises(AuthenticationError):
            self.h.auth.login("ext@example.com", PASSWORD)
        self.assertIn(SignInOutcome.WRONG_METHOD, outcomes(self.h))

    def test_session_expires_and_logout_ends_it(self) -> None:
        signed = self.h.auth.login("ana@example.com", PASSWORD)
        self.assertIsNotNone(self.h.auth.authenticate(signed.token))
        self.h.auth.logout(signed.token)
        self.assertIsNone(self.h.auth.authenticate(signed.token))
        again = self.h.auth.login("ana@example.com", PASSWORD)
        self.h.clock.advance(timedelta(hours=9))
        self.assertIsNone(self.h.auth.authenticate(again.token))
        self.assertIsNone(self.h.auth.authenticate(None))


class SetPasswordLinkTests(unittest.TestCase):
    """Reset and invite share one mechanism: one-time links minted when the mail is sent."""

    def setUp(self) -> None:
        self.h = make_harness()
        self.user = self.h.add_user("ana@example.com")

    def token(self) -> str:
        self.h.auth.request_password_reset("ana@example.com")
        link = self.h.notifier.sent[-1].link
        self.assertTrue(link.startswith("http://app.test/?reset_token="))
        return link.split("reset_token=")[1]

    def test_unknown_address_sends_nothing_and_does_not_fail(self) -> None:
        self.h.auth.request_password_reset("who@example.com")
        self.assertEqual(self.h.notifier.sent, [])

    def test_only_the_hash_is_stored(self) -> None:
        token = self.token()
        stored = self.h.auth._d.set_passwords
        self.assertIsNone(stored.get(token))
        self.assertIsNotNone(stored.get(hash_token(token)))

    def test_sets_password_revokes_sessions_and_is_single_use(self) -> None:
        old = self.h.auth.login("ana@example.com", PASSWORD)
        token = self.token()
        self.h.auth.set_password(token, "another-long-password")
        self.assertIsNone(self.h.auth.authenticate(old.token))  # sessions revoked
        self.assertTrue(self.h.auth.login("ana@example.com", "another-long-password").token)
        with self.assertRaises(AuthenticationError) as again:
            self.h.auth.set_password(token, "yet-another-password")
        self.assertEqual(again.exception.code, "reset_token_invalid")
        self.assertIn(SignInOutcome.PASSWORD_SET, outcomes(self.h))
        self.assertIn("user.password_set", self.h.actions())

    def test_reset_expires_after_60_minutes(self) -> None:
        token = self.token()
        self.h.clock.advance(timedelta(minutes=59))
        self.h.auth.set_password(token, "another-long-password")
        token = self.token()
        self.h.clock.advance(timedelta(minutes=61))
        with self.assertRaises(AuthenticationError):
            self.h.auth.set_password(token, "yet-another-password")

    def test_invite_lasts_72_hours(self) -> None:
        admin = Actor("1", "Admin")
        invited = self.h.auth.create_user(email="new@example.com", name="New", role_names=("viewer",), actor=admin)
        self.assertIsNone(invited.password_hash)
        self.assertIsNone(self.h.auth.send_invite(invited.id or 0, admin))  # mailed: no link back
        token = self.h.notifier.sent[-1].link.split("reset_token=")[1]
        self.h.clock.advance(timedelta(hours=71))
        self.h.auth.set_password(token, "brand-new-password")
        self.assertTrue(self.h.auth.login("new@example.com", "brand-new-password").token)
        second = self.h.auth.create_user(email="late@example.com", name="Late", actor=admin)
        self.h.auth.send_invite(second.id or 0, admin)
        late = self.h.notifier.sent[-1].link.split("reset_token=")[1]
        self.h.clock.advance(timedelta(hours=73))
        with self.assertRaises(AuthenticationError):
            self.h.auth.set_password(late, "brand-new-password")

    def test_reissue_invalidates_the_previous_link(self) -> None:
        first = self.token()
        second = self.token()
        self.assertNotEqual(first, second)
        with self.assertRaises(AuthenticationError):
            self.h.auth.set_password(first, "another-long-password")
        self.h.auth.set_password(second, "another-long-password")

    def test_weak_password_does_not_burn_the_link(self) -> None:
        token = self.token()
        with self.assertRaises(ValidationError):
            self.h.auth.set_password(token, "short")
        self.h.auth.set_password(token, "another-long-password")

    def test_reset_requests_are_rate_limited_silently(self) -> None:
        for _ in range(8):
            self.h.auth.request_password_reset("ana@example.com", ip="1.2.3.4")
        self.assertEqual(len(self.h.notifier.sent), 3)  # 3 per address per window
        self.h.clock.advance(timedelta(minutes=16))
        self.h.auth.request_password_reset("ana@example.com", ip="1.2.3.4")
        self.assertEqual(len(self.h.notifier.sent), 4)

    def test_reset_limit_per_ip_counts_unknown_addresses(self) -> None:
        for i in range(20):
            self.h.auth.request_password_reset(f"nobody{i}@example.com", ip="9.9.9.9")
        self.h.auth.request_password_reset("ana@example.com", ip="9.9.9.9")
        self.assertEqual(self.h.notifier.sent, [])  # the IP spent its 20
        self.h.auth.request_password_reset("ana@example.com", ip="8.8.8.8")
        self.assertEqual(len(self.h.notifier.sent), 1)

    def test_every_reset_request_is_logged(self) -> None:
        self.h.auth.request_password_reset("Who@Example.com", ip="1.2.3.4")
        (event,) = self.h.events.list_recent(1)
        self.assertEqual((event.outcome, event.email, event.detail), (SignInOutcome.RESET_REQUESTED, "who@example.com", "not_sent"))

    def test_prune_removes_expired_sessions_and_spent_links(self) -> None:
        self.h.auth.login("ana@example.com", PASSWORD)
        token = self.token()
        self.h.auth.set_password(token, "another-long-password")
        self.h.clock.advance(timedelta(hours=9))
        removed = self.h.auth.prune_expired()
        self.assertEqual(removed, {"sessions": 0, "set_password_tokens": 1})  # login session was revoked by the reset


class ReturnedLinkTests(unittest.TestCase):
    def test_without_mail_the_invite_link_goes_back_to_the_admin_once(self) -> None:
        h = make_harness(notifier_factory=lambda _users: ReturnLinkPasswordResetNotifier(log_link=False))
        admin = Actor("1", "Admin")
        user = h.auth.create_user(email="new@example.com", name="New", actor=admin)
        link = h.auth.send_invite(user.id or 0, admin)
        assert link
        h.auth.set_password(link.split("reset_token=")[1], "brand-new-password")
        # A public reset request never returns the link.
        self.assertIsNone(h.auth.request_password_reset("new@example.com"))


class AuditTests(unittest.TestCase):
    def test_sign_in_lockout_sign_out_and_role_changes_are_audited(self) -> None:
        h = make_harness(max_attempts=2)
        h.add_user("ana@example.com")
        for _ in range(2):
            with self.assertRaises(AuthenticationError):
                h.auth.login("ana@example.com", "nope")
        h.clock.advance(timedelta(minutes=16))
        signed = h.auth.login("ana@example.com", PASSWORD)
        h.auth.logout(signed.token)
        role = h.auth.save_role("auditor", "x", frozenset({"items.view"}), actor=Actor("9", "Root"))
        h.auth.delete_role(role.id or 0, Actor("9", "Root"))
        actions = h.actions()
        for expected in ("user.create", "user.lock", "user.sign_in", "user.sign_out", "role.create", "role.delete"):
            self.assertIn(expected, actions)
        lock = next(e for e in h.audit_log.list(AuditFilter(action="user.lock"), PageParams()).items)
        self.assertEqual(lock.actor.name, "ana")


class AdminTests(unittest.TestCase):
    def setUp(self) -> None:
        self.h = make_harness()

    def test_create_admin_is_idempotent_and_resets_password(self) -> None:
        a = self.h.auth.create_admin("root@example.com", "Root", "first-long-password")
        b = self.h.auth.create_admin("root@example.com", "Root", "second-long-password")
        self.assertEqual(a.id, b.id)
        signed = self.h.auth.login("root@example.com", "second-long-password")
        principal = self.h.auth.authenticate(signed.token)
        assert principal
        self.assertIn("roles.manage", principal.permissions)

    def test_duplicate_email_and_unknown_role(self) -> None:
        self.h.add_user("ana@example.com")
        with self.assertRaises(ConflictError):
            self.h.add_user("ana@example.com")
        with self.assertRaises(NotFoundError):
            self.h.auth.create_user(email="b@example.com", name="B", password=PASSWORD, role_names=("ghost",))

    def test_claveunica_account_needs_a_valid_run(self) -> None:
        with self.assertRaises(ValidationError):
            self.h.auth.create_user(email="c@example.com", name="C", auth_method=AuthMethod.CLAVEUNICA, run="1-8")
        user = self.h.auth.create_user(
            email="c@example.com", name="C", auth_method=AuthMethod.CLAVEUNICA, run="44.444.444-4"
        )
        self.assertEqual(user.run, "44444444-4")

    def test_roles_are_editable_data(self) -> None:
        role = self.h.auth.save_role("auditor", "Lee", frozenset({"items.view", "signins.view"}))
        self.h.add_user("aud@example.com", roles=("auditor",))
        signed = self.h.auth.login("aud@example.com", PASSWORD)
        principal = self.h.auth.authenticate(signed.token)
        assert principal
        self.assertIn("signins.view", principal.permissions)
        self.h.auth.save_role("auditor", "Lee", frozenset({"items.view"}), role.id)
        principal = self.h.auth.authenticate(signed.token)
        assert principal
        self.assertNotIn("signins.view", principal.permissions)
        with self.assertRaises(ValidationError):
            self.h.auth.save_role("bad", "", frozenset({"made.up"}))
        with self.assertRaises(ConflictError):
            self.h.auth.delete_role(role.id or 0)  # still assigned
        system = next(r for r in self.h.auth.list_roles() if r.system)
        with self.assertRaises(ConflictError):
            self.h.auth.delete_role(system.id or 0)


class TimingTests(unittest.TestCase):
    def test_lock_message_mentions_minutes(self) -> None:
        h = make_harness(max_attempts=1)
        h.add_user("ana@example.com")
        with self.assertRaises(AuthenticationError) as ctx:
            h.auth.login("ana@example.com", "nope")
        self.assertIn("15 min", str(ctx.exception))
        h.clock.advance(timedelta(minutes=5))
        with self.assertRaises(AuthenticationError) as again:
            h.auth.login("ana@example.com", PASSWORD)
        self.assertIn("10 min", str(again.exception))


if __name__ == "__main__":
    unittest.main()
