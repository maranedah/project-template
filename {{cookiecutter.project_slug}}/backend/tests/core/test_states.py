import unittest
from datetime import UTC, datetime
from enum import StrEnum

from app.domain.models import JOB_TRANSITIONS, Job, JobStatus
from app.domain.states import (
    InvalidTransitionError,
    ReasonRequiredError,
    TransitionTable,
    require_reason,
)


class Light(StrEnum):
    RED = "red"
    GREEN = "green"
    OFF = "off"


TABLE = TransitionTable(
    "light", Light, {Light.RED: [Light.GREEN], Light.GREEN: [Light.RED, Light.OFF], Light.OFF: []}
)


class TransitionTableTests(unittest.TestCase):
    def test_allowed_move_returns_record(self) -> None:
        t = TABLE.transition(Light.RED, Light.GREEN, action="go", reason="rush", who="x")
        self.assertEqual(
            (t.field, t.from_state, t.to_state, t.action, t.reason),
            ("status", "red", "green", "go", "rush"),
        )
        self.assertEqual(t.detail, {"who": "x"})

    def test_forbidden_move_raises_conflict(self) -> None:
        with self.assertRaises(InvalidTransitionError) as ctx:
            TABLE.transition(Light.RED, Light.OFF, action="switch_off")
        self.assertEqual(ctx.exception.code, "invalid_transition.switch_off")

    def test_terminal_and_targets(self) -> None:
        self.assertTrue(TABLE.is_terminal(Light.OFF))
        self.assertEqual(TABLE.targets(Light.GREEN), {Light.RED, Light.OFF})

    def test_table_must_cover_every_state(self) -> None:
        with self.assertRaises(ValueError):
            TransitionTable("light", Light, {Light.RED: []})

    def test_require_reason(self) -> None:
        self.assertEqual(require_reason("  why ", action="cancel"), "why")
        with self.assertRaises(ReasonRequiredError):
            require_reason("  ", action="cancel")


class JobLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.job = Job(1, "noop", "{}", JobStatus.QUEUED, 0, None)
        self.until = datetime(2026, 1, 1, tzinfo=UTC)

    def test_happy_path(self) -> None:
        leased, t1 = self.job.lease(self.until)
        done, t2 = leased.complete()
        self.assertEqual(
            (leased.attempts, done.status, done.lease_until), (1, JobStatus.DONE, None)
        )
        self.assertEqual((t1.action, t2.to_state), ("lease", "done"))

    def test_fail_requeues_until_exhausted(self) -> None:
        leased, _ = self.job.lease(self.until)
        requeued, t = leased.fail(max_attempts=2)
        self.assertEqual((requeued.status, t.action), (JobStatus.QUEUED, "requeue"))
        last, t = requeued.lease(self.until)[0].fail(max_attempts=2)
        self.assertEqual((last.status, t.action), (JobStatus.FAILED, "fail"))

    def test_cannot_complete_a_queued_job_or_revive_a_done_one(self) -> None:
        with self.assertRaises(InvalidTransitionError):
            self.job.complete()
        done, _ = self.job.lease(self.until)[0].complete()
        with self.assertRaises(InvalidTransitionError):
            done.lease(self.until)

    def test_table_is_exhaustive(self) -> None:
        self.assertTrue(JOB_TRANSITIONS.is_terminal(JobStatus.FAILED))


if __name__ == "__main__":
    unittest.main()
