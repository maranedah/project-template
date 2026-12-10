"""Item use cases. Application layer: depends on domain only (lint-enforced)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.application.audit import AuditService
from app.domain.audit import Actor
from app.domain.models import Item, ValidationError
from app.domain.ports import ItemRepository


class ItemService:
    def __init__(self, repo: ItemRepository, audit: AuditService | None = None) -> None:
        self._repo = repo
        self._audit = audit

    def create_item(self, name: str, source: str, actor: Actor | None = None) -> Item:
        name = name.strip()
        source = source.strip()
        if not name:
            raise ValidationError("name must be non-empty")
        if not source:
            raise ValidationError("source must be non-empty (file:|api:|url:|manual:)")
        item = self._repo.add(
            Item(id=None, name=name, source=source, created_at=datetime.now(UTC))
        )
        if self._audit is not None:
            self._audit.record(actor or Actor(), "item.create", "item", item.id, after=item)
        return item

    def list_items(self) -> list[Item]:
        return self._repo.list_all()
