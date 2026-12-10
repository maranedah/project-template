"""Seed of the template database. Keep it as small as the tests allow (it is part of the
template key: change it and the template rebuilds). Make it idempotent: it also feeds
demo environments, and a rerun must not collide with itself."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.engine import Engine

from app.domain.models import Item
from app.infrastructure.persistence.repositories import SqlItemRepository


def seed(engine: Engine, items: int) -> None:
    repo = SqlItemRepository(engine)
    if repo.list_all():
        return
    for n in range(1, items + 1):
        repo.add(
            Item(id=None, name=f"Seed item {n}", source="manual:seed", created_at=datetime.now(UTC))
        )
