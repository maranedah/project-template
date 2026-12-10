"""Audit use cases: record who did what, and read the history back."""

from __future__ import annotations

from collections.abc import Mapping

from app.domain.audit import Actor, AuditEvent, AuditFilter, AuditLog, snapshot
from app.domain.clock import Clock
from app.domain.pagination import Page, PageParams
from app.domain.states import Transition


class AuditService:
    def __init__(self, log: AuditLog, clock: Clock) -> None:
        self._log = log
        self._clock = clock

    def record(
        self,
        actor: Actor,
        action: str,
        entity: str,
        entity_id: object | None,
        *,
        before: object | None = None,
        after: object | None = None,
        detail: Mapping[str, object] | None = None,
        ip: str | None = None,
        user_agent: str | None = None,
    ) -> AuditEvent:
        """Append one event. `before`/`after` take a dataclass or a dict (snapshotted
        without sensitive fields). `action` is `<entity>.<verb>`."""
        return self._log.record(
            AuditEvent(
                id=0,
                ts=self._clock.now(),
                actor=actor,
                action=action,
                entity=entity,
                entity_id=str(entity_id) if entity_id is not None else None,
                before=snapshot(before) if before is not None else None,
                after=snapshot(after) if after is not None else None,
                detail=snapshot(dict(detail or {})),
                ip=ip,
                user_agent=user_agent,
            )
        )

    def record_transition(
        self,
        actor: Actor,
        entity: str,
        entity_id: object | None,
        transition: Transition,
        *,
        detail: Mapping[str, object] | None = None,
        ip: str | None = None,
        user_agent: str | None = None,
    ) -> AuditEvent:
        """Audit the `Transition` a domain method returned: action `<entity>.<action>`,
        before/after hold the state column, the reason goes in `detail`."""
        extra: dict[str, object] = {**transition.detail, **(detail or {})}
        if transition.reason:
            extra["reason"] = transition.reason
        return self.record(
            actor,
            f"{entity}.{transition.action}",
            entity,
            entity_id,
            before={transition.field: transition.from_state},
            after={transition.field: transition.to_state},
            detail=extra,
            ip=ip,
            user_agent=user_agent,
        )

    def history(self, entity: str, entity_id: object) -> list[AuditEvent]:
        return self._log.for_entity(entity, str(entity_id))

    def search(self, flt: AuditFilter, params: PageParams) -> Page[AuditEvent]:
        return self._log.list(flt, params)
