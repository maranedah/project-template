"""Explicit state machines (golden rule 6).

Every life cycle is one `StrEnum` plus one `TransitionTable` (the allowed moves). A named
domain method on the entity:

1. asks the table for the move: `TABLE.transition(current, target, action="approve")`
   raises `InvalidTransitionError` (HTTP 409) when the move is not in the table;
2. builds the new entity with the new state;
3. returns the `Transition` record next to it. The application layer persists that record
   (audit log, history table) together with who did it and when: see
   `app.application.audit.AuditService.record_transition`.

Never deduce a state from a null timestamp, a boolean combination or a count.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from app.domain.errors import ConflictError, DomainError


class InvalidTransitionError(ConflictError):
    code = "invalid_transition"


class ReasonRequiredError(DomainError):
    code = "reason_required"


@dataclass(frozen=True, slots=True)
class Transition:
    """One state change of one entity, without actor or time (the caller adds them)."""

    field: str  # name of the state column: "status", "payment_status", ...
    from_state: str
    to_state: str
    action: str  # name of the domain method: "lease", "approve", ...
    reason: str | None = None
    detail: dict[str, object] = field(default_factory=dict)


class TransitionTable[S: StrEnum]:
    """Allowed moves of one life cycle. Exhaustive: every enum member has an entry
    (an empty one marks a terminal state), so adding a state forces a decision."""

    def __init__(
        self,
        entity: str,
        states: type[S],
        allowed: Mapping[S, Iterable[S]],
        *,
        field: str = "status",
    ) -> None:
        missing = [s.value for s in states if s not in allowed]
        if missing:
            raise ValueError(f"{entity}: transition table lacks entries for {missing}")
        self.entity = entity
        self.field = field
        self._allowed = {state: frozenset(targets) for state, targets in allowed.items()}

    def targets(self, current: S) -> frozenset[S]:
        return self._allowed[current]

    def can(self, current: S, target: S) -> bool:
        return target in self._allowed[current]

    def is_terminal(self, current: S) -> bool:
        return not self._allowed[current]

    def transition(
        self,
        current: S,
        target: S,
        *,
        action: str,
        reason: str | None = None,
        **detail: object,
    ) -> Transition:
        if not self.can(current, target):
            names = ", ".join(sorted(t.value for t in self._allowed[current])) or "none"
            raise InvalidTransitionError(
                f"No se puede {action.replace('_', ' ')} ({self.entity}): de «{current.value}» "
                f"a «{target.value}». Estados siguientes permitidos: {names}.",
                code=f"invalid_transition.{action}",
            )
        return Transition(
            field=self.field,
            from_state=current.value,
            to_state=target.value,
            action=action,
            reason=reason,
            detail=dict(detail),
        )


def require_reason(reason: str | None, *, action: str) -> str:
    """Destructive or exceptional actions need a non-empty reason."""
    text = (reason or "").strip()
    if not text:
        raise ReasonRequiredError(f"Debe indicar el motivo para {action.replace('_', ' ')}.")
    return text
