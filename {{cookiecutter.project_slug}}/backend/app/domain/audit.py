"""Audit log: who did what to which entity, when, and the before/after.

Append-only (the database rejects UPDATE/DELETE/TRUNCATE; migration 0003). The actor is a
plain value (id + display name, both optional): the name is copied into the row because
people get renamed and the log must keep what was true at the time.

Action codes are `<entity>.<verb>` (`item.create`, `job.requeue`). Transitions of a state
machine are recorded through `AuditService.record_transition`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Protocol
from uuid import UUID

from app.domain.pagination import Page, PageParams

# Keys whose value never reaches the log (matched as lowercase substrings).
SENSITIVE_KEYS = ("password", "secret", "token", "hash", "api_key", "authorization", "cookie")


@dataclass(frozen=True, slots=True)
class Actor:
    """Who acted. `id=None` and `name=None` = unknown; `Actor.system()` = a job or a task."""

    id: str | None = None
    name: str | None = None

    @classmethod
    def system(cls) -> Actor:
        return cls(id=None, name="system")


@dataclass(frozen=True, slots=True)
class AuditEvent:
    id: int  # 0 until persisted
    ts: datetime
    actor: Actor
    action: str
    entity: str
    entity_id: str | None = None
    before: dict[str, object] | None = None
    after: dict[str, object] | None = None
    detail: dict[str, object] = field(default_factory=dict)
    ip: str | None = None
    user_agent: str | None = None


@dataclass(frozen=True, slots=True)
class AuditFilter:
    actor_id: str | None = None
    action: str | None = None
    entity: str | None = None
    entity_id: str | None = None
    since: datetime | None = None
    until: datetime | None = None


class AuditLog(Protocol):
    def record(self, event: AuditEvent) -> AuditEvent:
        """Append the event; returns it with its id."""
        ...

    def list(self, flt: AuditFilter, params: PageParams) -> Page[AuditEvent]:
        """Newest first. `params.sort` may be ts | action | entity | actor_name."""
        ...

    def for_entity(self, entity: str, entity_id: str, limit: int = 200) -> list[AuditEvent]:
        """History of one entity, newest first."""
        ...


def snapshot(value: object) -> dict[str, object]:
    """JSON-safe copy of an entity (dataclass or mapping) without sensitive fields."""
    plain = _plain(value)
    if not isinstance(plain, dict):
        raise TypeError(f"cannot snapshot {type(value).__name__}: need a dataclass or mapping")
    return plain


def _plain(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        value = {f.name: getattr(value, f.name) for f in fields(value)}
    if isinstance(value, Mapping):
        return {
            str(k): _plain(v)
            for k, v in value.items()
            if not any(s in str(k).lower() for s in SENSITIVE_KEYS)
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [_plain(v) for v in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, UUID | Decimal):
        return str(value)
    return value
