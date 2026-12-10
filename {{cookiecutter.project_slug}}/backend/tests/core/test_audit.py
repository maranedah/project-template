import unittest
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from app.application.audit import AuditService
from app.application.item_service import ItemService
from app.domain.audit import Actor, AuditFilter, snapshot
from app.domain.clock import FixedClock
from app.domain.models import JOB_TRANSITIONS, JobStatus
from app.domain.pagination import PageParams
from app.infrastructure.persistence.audit import InMemoryAuditLog
from app.infrastructure.persistence.repositories import InMemoryItemRepository

NOW = datetime(2026, 3, 1, 15, 0, tzinfo=UTC)


class Color(StrEnum):
    RED = "red"


@dataclass
class Thing:
    name: str
    color: Color
    when: datetime
    api_key: str = "s3cret"


class SnapshotTests(unittest.TestCase):
    def test_json_safe_without_sensitive_fields(self) -> None:
        snap = snapshot({"thing": Thing("a", Color.RED, NOW), "ids": {1, 2}, "Password": "x"})
        self.assertEqual(snap["thing"], {"name": "a", "color": "red", "when": NOW.isoformat()})
        self.assertNotIn("Password", snap)

    def test_rejects_scalars(self) -> None:
        with self.assertRaises(TypeError):
            snapshot("text")


class AuditServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.log = InMemoryAuditLog()
        self.clock = FixedClock(NOW)
        self.service = AuditService(self.log, self.clock)
        self.ana = Actor("u1", "Ana")

    def test_record_stamps_time_and_stringifies_entity_id(self) -> None:
        event = self.service.record(
            self.ana, "thing.create", "thing", 5, after=Thing("a", Color.RED, NOW)
        )
        self.assertEqual((event.id, event.ts, event.entity_id), (1, NOW, "5"))
        self.assertNotIn("api_key", event.after or {})

    def test_record_transition(self) -> None:
        move = JOB_TRANSITIONS.transition(
            JobStatus.QUEUED, JobStatus.LEASED, action="lease", reason="r"
        )
        event = self.service.record_transition(Actor.system(), "job", 9, move)
        self.assertEqual(event.action, "job.lease")
        self.assertEqual((event.before, event.after), ({"status": "queued"}, {"status": "leased"}))
        self.assertEqual(event.detail, {"reason": "r"})

    def test_history_is_newest_first_and_search_filters(self) -> None:
        self.service.record(self.ana, "thing.create", "thing", 1)
        self.clock.advance(__import__("datetime").timedelta(minutes=1))
        self.service.record(Actor("u2", "Bo"), "thing.update", "thing", 1)
        self.assertEqual(
            [e.action for e in self.service.history("thing", 1)], ["thing.update", "thing.create"]
        )
        page = self.service.search(AuditFilter(actor_id="u1"), PageParams())
        self.assertEqual([e.action for e in page.items], ["thing.create"])

    def test_item_service_audits_creation(self) -> None:
        items = ItemService(InMemoryItemRepository(), self.service)
        item = items.create_item("Condor", "manual:t", self.ana)
        (event,) = self.service.history("item", item.id)
        self.assertEqual(
            (event.action, event.actor, (event.after or {})["name"]),
            ("item.create", self.ana, "Condor"),
        )


if __name__ == "__main__":
    unittest.main()
