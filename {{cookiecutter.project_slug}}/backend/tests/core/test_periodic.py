import unittest
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.application.item_service import ItemService
from app.domain.clock import FixedClock
from app.domain.task_runs import TaskRunStatus
from app.infrastructure.api.app import create_app
from app.infrastructure.api.tasks import build_tasks_router
from app.infrastructure.persistence.repositories import InMemoryItemRepository
from app.infrastructure.persistence.task_runs import InMemoryTaskRunRepository
from app.periodic import Cadence, LocalScheduler, PeriodicRegistry, TaskRunner

NOW = datetime(2026, 1, 10, tzinfo=UTC)


class RegistryAndRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[str] = []
        self.registry = PeriodicRegistry()
        self.registry.register("a", Cadence.HOURLY, lambda: self._ok("a"))
        self.registry.register("b", Cadence.HOURLY, lambda: 1 / 0)
        self.registry.register("c", Cadence.DAILY, lambda: self._ok("c"))
        self.runs = InMemoryTaskRunRepository()
        self.runner = TaskRunner(self.registry, self.runs, FixedClock(NOW))

    def _ok(self, name: str) -> dict[str, object]:
        self.calls.append(name)
        return {"done": name}

    def test_duplicate_registration_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.registry.register("a", Cadence.DAILY, lambda: None)

    def test_cadences_sorted_by_length(self) -> None:
        self.assertEqual(self.registry.cadences(), [Cadence.HOURLY, Cadence.DAILY])

    def test_cadence_runs_its_tasks_and_a_failure_does_not_stop_the_rest(self) -> None:
        results = self.runner.run_cadence(Cadence.HOURLY, "manual")
        self.assertEqual(
            [r.status for r in results], [TaskRunStatus.COMPLETED, TaskRunStatus.FAILED]
        )
        self.assertEqual(self.calls, ["a"])
        last = self.runs.last("b")
        self.assertTrue(last and last.error and "ZeroDivisionError" in last.error)
        a = self.runs.last("a")
        self.assertTrue(a and a.result == {"done": "a"} and a.finished_at == NOW)

    def test_local_scheduler_runs_tasks_when_due(self) -> None:
        scheduler = LocalScheduler(self.runner, enabled=True)
        due: dict[str, float] = {}
        scheduler.run_due(due, 0.0)
        self.assertEqual(self.calls, [])  # nothing is due at start
        scheduler.run_due(due, 3600.0)
        self.assertEqual(self.calls, ["a"])  # hourly is due, daily is not
        scheduler.run_due(due, 3601.0)
        self.assertEqual(self.calls, ["a"])  # next run was pushed an hour out

    def test_disabled_scheduler_starts_no_thread(self) -> None:
        scheduler = LocalScheduler(self.runner, enabled=False)
        scheduler.start()
        scheduler.stop()


class TasksEndpointTests(unittest.TestCase):
    def client(self, token: str) -> TestClient:
        registry = PeriodicRegistry()
        registry.register("a", Cadence.EVERY_5_MINUTES, lambda: {"n": 1})
        runner = TaskRunner(registry, InMemoryTaskRunRepository(), FixedClock(NOW))
        app = create_app(
            ItemService(InMemoryItemRepository()), routers=[build_tasks_router(runner, token)]
        )
        return TestClient(app)

    def test_runs_cadence_with_valid_token(self) -> None:
        r = self.client("t0k").post("/tasks/periodic/5m", headers={"Authorization": "Bearer t0k"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["runs"][0]["result"], {"n": 1})

    def test_rejects_missing_or_wrong_token(self) -> None:
        client = self.client("t0k")
        self.assertEqual(client.post("/tasks/periodic/5m").status_code, 401)
        self.assertEqual(
            client.post("/tasks/periodic/5m", headers={"Authorization": "Bearer no"}).status_code,
            401,
        )

    def test_disabled_without_configured_token(self) -> None:
        r = self.client("").post("/tasks/periodic/5m", headers={"Authorization": "Bearer "})
        self.assertEqual(r.status_code, 403)

    def test_unknown_cadence_is_422(self) -> None:
        r = self.client("t").post("/tasks/periodic/7m", headers={"Authorization": "Bearer t"})
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
