"""Demo data: python -m app.seed (also the Cloud Run seed job).

Idempotent and additive: running it twice changes nothing. Every seeded datum carries a
`source` of `seed:demo`. Layers that need demo data (users, roles) add their own seed
step below; keep each step safe to re-run.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from app.composition import build_engine
from app.domain.models import Item
from app.infrastructure.persistence.repositories import SqlItemRepository
from app.settings import load_settings

log = logging.getLogger(__name__)

DEMO_ITEMS = ["Ejemplo 1", "Ejemplo 2"]


def seed_items(repo: SqlItemRepository) -> int:
    existing = {item.name for item in repo.list_all()}
    created = 0
    for name in DEMO_ITEMS:
        if name not in existing:
            repo.add(Item(id=None, name=name, source="seed:demo", created_at=datetime.now(UTC)))
            created += 1
    return created


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    engine = build_engine(load_settings())
    created = seed_items(SqlItemRepository(engine))
    log.info("seed: %d item(s) created", created)


if __name__ == "__main__":
    main()
