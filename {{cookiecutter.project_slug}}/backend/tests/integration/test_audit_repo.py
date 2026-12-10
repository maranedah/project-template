"""SqlAuditLog against Postgres: round trip, filters, and the append-only trigger."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.domain.audit import Actor, AuditEvent, AuditFilter
from app.domain.pagination import PageParams
from app.infrastructure.persistence.audit import SqlAuditLog

pytestmark = pytest.mark.integration


def _event(entity: str, action: str = "thing.create", **kw: object) -> AuditEvent:
    return AuditEvent(
        id=0,
        ts=datetime.now(UTC),
        actor=Actor("u1", "Ana"),
        action=action,
        entity=entity,
        entity_id="7",
        **kw,  # type: ignore[arg-type]
    )


def test_round_trip_keeps_actor_before_after(engine: sa.Engine) -> None:
    log, entity = SqlAuditLog(engine), f"e{uuid4().hex[:8]}"
    stored = log.record(
        _event(entity, before={"status": "a"}, after={"status": "b"}, detail={"k": 1})
    )
    assert stored.id > 0
    (found,) = log.for_entity(entity, "7")
    assert found.actor == Actor("u1", "Ana")
    assert (found.before, found.after, found.detail) == ({"status": "a"}, {"status": "b"}, {"k": 1})


def test_filters_and_paging(engine: sa.Engine) -> None:
    log, entity = SqlAuditLog(engine), f"e{uuid4().hex[:8]}"
    for action in ("thing.create", "thing.update", "thing.update"):
        log.record(_event(entity, action))
    page = log.list(AuditFilter(entity=entity, action="thing.update"), PageParams(page_size=1))
    assert (page.total, len(page.items)) == (2, 1)
    future = datetime.now(UTC) + timedelta(days=1)
    assert log.list(AuditFilter(entity=entity, since=future), PageParams()).total == 0


def test_update_delete_truncate_are_rejected(engine: sa.Engine) -> None:
    log, entity = SqlAuditLog(engine), f"e{uuid4().hex[:8]}"
    log.record(_event(entity))
    for sql in (
        f"UPDATE audit_log SET action = 'x' WHERE entity = '{entity}'",
        f"DELETE FROM audit_log WHERE entity = '{entity}'",
        "TRUNCATE audit_log",
    ):
        with pytest.raises(sa.exc.DBAPIError, match="append-only"), engine.begin() as conn:
            conn.execute(sa.text(sql))
    assert len(log.for_entity(entity, "7")) == 1
