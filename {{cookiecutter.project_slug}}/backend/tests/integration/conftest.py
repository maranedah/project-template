"""Integration fixtures: one database per xdist worker, cloned from the migrated, seeded
template (see prepare_db.py). Skips cleanly when Postgres is not reachable."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
import sqlalchemy as sa

from tests.integration import prepare_db

OWNER_URL = os.environ.get("APP_TEST_OWNER_URL")


def _unreachable_reason() -> str | None:
    if not OWNER_URL:
        return "APP_TEST_OWNER_URL is not set: run `make test-integration` with the db up"
    try:
        engine = sa.create_engine(
            prepare_db.with_db(OWNER_URL, "postgres"), connect_args={"connect_timeout": 2}
        )
        with engine.connect():
            pass
        engine.dispose()
    except sa.exc.SQLAlchemyError:
        return "Postgres is not reachable: start it with `docker compose up -d db`"
    return None


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    reason = _unreachable_reason()
    if reason is None:
        return
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(pytest.mark.skip(reason=reason))


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """URL of this worker's private database (a clone of the template)."""
    assert OWNER_URL
    name = f"{prepare_db.WORKER_PREFIX}{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"
    prepare_db.clone(prepare_db.template(), name)
    try:
        yield prepare_db.with_db(OWNER_URL, name)
    finally:
        prepare_db.drop(name)


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[sa.Engine]:
    eng = sa.create_engine(database_url)
    yield eng
    eng.dispose()
