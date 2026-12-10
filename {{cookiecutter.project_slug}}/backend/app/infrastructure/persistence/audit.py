"""Audit log adapters: Postgres (append-only table, migration 0003) and in-memory twin."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    Text,
    func,
    insert,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine, Row

from app.domain.audit import Actor, AuditEvent, AuditFilter
from app.domain.pagination import Page, PageParams

metadata = MetaData()

audit_log_table = Table(
    "audit_log",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("ts", DateTime(timezone=True), nullable=False),
    Column("actor_id", String(100)),
    Column("actor_name", String(200)),
    Column("action", String(100), nullable=False),
    Column("entity", String(60), nullable=False),
    Column("entity_id", String(100)),
    Column("before", JSONB),
    Column("after", JSONB),
    Column("detail", JSONB, nullable=False),
    Column("ip", String(64)),
    Column("user_agent", Text),
)

_SORTABLE = {
    "ts": audit_log_table.c.ts,
    "action": audit_log_table.c.action,
    "entity": audit_log_table.c.entity,
    "actor_name": audit_log_table.c.actor_name,
}


def _event(row: Row[Any]) -> AuditEvent:
    return AuditEvent(
        id=row.id,
        ts=row.ts,
        actor=Actor(id=row.actor_id, name=row.actor_name),
        action=row.action,
        entity=row.entity,
        entity_id=row.entity_id,
        before=row.before,
        after=row.after,
        detail=row.detail or {},
        ip=row.ip,
        user_agent=row.user_agent,
    )


class SqlAuditLog:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(self, event: AuditEvent) -> AuditEvent:
        values = {
            "ts": event.ts,
            "actor_id": event.actor.id,
            "actor_name": event.actor.name,
            "action": event.action,
            "entity": event.entity,
            "entity_id": event.entity_id,
            "before": event.before,
            "after": event.after,
            "detail": event.detail,
            "ip": event.ip,
            "user_agent": event.user_agent,
        }
        with self._engine.begin() as conn:
            new_id = conn.execute(
                insert(audit_log_table).values(**values).returning(audit_log_table.c.id)
            ).scalar_one()
        return replace(event, id=new_id)

    def list(self, flt: AuditFilter, params: PageParams) -> Page[AuditEvent]:
        t = audit_log_table
        conditions = []
        if flt.actor_id is not None:
            conditions.append(t.c.actor_id == flt.actor_id)
        if flt.action is not None:
            conditions.append(t.c.action == flt.action)
        if flt.entity is not None:
            conditions.append(t.c.entity == flt.entity)
        if flt.entity_id is not None:
            conditions.append(t.c.entity_id == flt.entity_id)
        if flt.since is not None:
            conditions.append(t.c.ts >= flt.since)
        if flt.until is not None:
            conditions.append(t.c.ts < flt.until)
        column = _SORTABLE.get(params.sort or "ts", t.c.ts)
        order = column.asc() if params.sort and params.dir == "asc" else column.desc()
        with self._engine.connect() as conn:
            total = conn.execute(
                select(func.count()).select_from(t).where(*conditions)
            ).scalar_one()
            rows = conn.execute(
                select(t)
                .where(*conditions)
                .order_by(order, t.c.id.desc())
                .limit(params.page_size)
                .offset(params.offset)
            ).all()
        return Page([_event(r) for r in rows], total, params.page, params.page_size)

    def for_entity(self, entity: str, entity_id: str, limit: int = 200) -> list[AuditEvent]:
        t = audit_log_table
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(t)
                .where(t.c.entity == entity, t.c.entity_id == entity_id)
                .order_by(t.c.ts.desc(), t.c.id.desc())
                .limit(limit)
            ).all()
        return [_event(r) for r in rows]


class InMemoryAuditLog:
    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    def record(self, event: AuditEvent) -> AuditEvent:
        stored = replace(event, id=len(self._events) + 1)
        self._events.append(stored)
        return stored

    def _matching(self, flt: AuditFilter) -> list[AuditEvent]:
        return [
            e
            for e in self._events
            if (flt.actor_id is None or e.actor.id == flt.actor_id)
            and (flt.action is None or e.action == flt.action)
            and (flt.entity is None or e.entity == flt.entity)
            and (flt.entity_id is None or e.entity_id == flt.entity_id)
            and (flt.since is None or e.ts >= flt.since)
            and (flt.until is None or e.ts < flt.until)
        ]

    def list(self, flt: AuditFilter, params: PageParams) -> Page[AuditEvent]:
        key = params.sort if params.sort in _SORTABLE else "ts"
        reverse = not (params.sort and params.dir == "asc")

        def sort_key(e: AuditEvent) -> tuple[Any, int]:
            value = e.actor.name or "" if key == "actor_name" else getattr(e, key)
            return value, e.id

        return Page.from_list(sorted(self._matching(flt), key=sort_key, reverse=reverse), params)

    def for_entity(self, entity: str, entity_id: str, limit: int = 200) -> list[AuditEvent]:
        found = self._matching(AuditFilter(entity=entity, entity_id=entity_id))
        return sorted(found, key=lambda e: (e.ts, e.id), reverse=True)[:limit]
