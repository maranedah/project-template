"""Template database for integration tests: migrated, ANALYZEd and seeded once per content
key, cloned per pytest-xdist worker with `CREATE DATABASE ... TEMPLATE`.

    python tests/integration/prepare_db.py key       # template name for the current content
    python tests/integration/prepare_db.py template  # ensure the template; print its name
    python tests/integration/prepare_db.py clean     # drop worker DBs and stale templates

Needs `APP_TEST_OWNER_URL` (a role that can CREATE DATABASE, connected to the `postgres`
database). Only touches databases named `it_tpl_*` / `it_w_*`. Docs:
docs/03-technical/07-e2e-validation/04-integration-tests.md
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.engine import URL, make_url

BACKEND = Path(__file__).resolve().parents[2]
CACHE = Path(os.environ["APP_IT_CACHE"]) if os.environ.get("APP_IT_CACHE") else None
TEMPLATE_PREFIX = "it_tpl_"
WORKER_PREFIX = "it_w_"
LOCK_ID = 727_001  # advisory lock: one process builds the template, the rest wait
# Everything that decides the seed's size/shape. Part of the key: change it, rebuild.
SEED_SETTINGS = {"items": "20"}


def key() -> str:
    """Hash of what determines the template: migrations, app code, seed, pins."""
    h = hashlib.sha256(repr(sorted(SEED_SETTINGS.items())).encode())
    files = [BACKEND / "pyproject.toml", BACKEND / "requirements.txt", BACKEND / "db/alembic.ini"]
    files += [BACKEND / "tests/integration/seed.py"]
    for root in ("db/migrations", "app"):
        files += [p for p in (BACKEND / root).rglob("*") if p.is_file()]
    for p in sorted(f for f in files if "__pycache__" not in f.parts and f.suffix != ".pyc"):
        h.update(str(p.relative_to(BACKEND)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:12]


def _log(msg: str) -> None:
    print(f"[prepare_db] {msg}", file=sys.stderr, flush=True)


def owner_url() -> URL:
    url = os.environ.get("APP_TEST_OWNER_URL")
    if not url:
        raise SystemExit("APP_TEST_OWNER_URL is not set (make test-integration sets it)")
    return make_url(url)


def with_db(url: URL | str, name: str) -> str:
    return make_url(url).set(database=name).render_as_string(hide_password=False)


def admin_engine() -> sa.Engine:
    return sa.create_engine(with_db(owner_url(), "postgres"), isolation_level="AUTOCOMMIT")


def _exists(c: sa.Connection, name: str) -> bool:
    return bool(
        c.execute(sa.text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}).first()
    )


def _create(c: sa.Connection, name: str, template: str | None = None) -> None:
    assert name.startswith("it_"), name  # never the app's own database
    c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    tpl = f' TEMPLATE "{template}"' if template else ""
    for attempt in range(20):
        try:
            c.execute(sa.text(f'CREATE DATABASE "{name}"{tpl}'))
            return
        except sa.exc.OperationalError:  # another worker is copying the template right now
            if attempt == 19:
                raise
            time.sleep(0.5)


def _analyze(url: str) -> None:
    """Planner statistics live in the template and clones inherit them. Without them the
    planner can pick a nested-loop semi join and a 0.7 s query takes 18 s (TrazaCard)."""
    engine = sa.create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as c:
            c.execute(sa.text("ANALYZE"))
    finally:
        engine.dispose()


def _pg(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def template() -> str:
    """Name of the current template; builds it (or restores the CI dump) if missing."""
    name = f"{TEMPLATE_PREFIX}{key()}"
    dump = CACHE / f"{name}.dump" if CACHE else None
    with admin_engine().connect() as c:
        c.execute(sa.text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
        try:
            if _exists(c, name):
                return name
            tmp = f"{name}_b"
            _create(c, tmp)
            url = with_db(owner_url(), tmp)
            t0 = time.monotonic()
            if dump is not None and dump.exists():
                subprocess.run(
                    ["pg_restore", "--no-owner", "--exit-on-error", "-d", _pg(url), str(dump)],
                    check=True,
                )
                _analyze(url)  # a dump carries no planner statistics: ANALYZE after pg_restore
                _log(f"restored from {dump.name} in {time.monotonic() - t0:.1f} s")
            else:
                env = {**os.environ, "APP_DATABASE_SYNC_URL": url}
                subprocess.run(
                    [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
                    check=True,
                    cwd=BACKEND / "db",
                    env=env,
                    stdout=sys.stderr,
                )
                _log(f"migrated in {time.monotonic() - t0:.1f} s")
                sys.path.insert(0, str(BACKEND))
                sys.path.insert(0, str(BACKEND / "tests/integration"))
                from seed import seed  # type: ignore[import-not-found]

                engine = sa.create_engine(url)
                try:
                    seed(engine, int(SEED_SETTINGS["items"]))
                finally:
                    engine.dispose()
                _analyze(url)
                _log(f"seeded in {time.monotonic() - t0:.1f} s (total)")
                if dump is not None:
                    CACHE.mkdir(parents=True, exist_ok=True)  # type: ignore[union-attr]
                    subprocess.run(
                        ["pg_dump", "-Fc", "--no-owner", "-f", str(dump), _pg(url)], check=True
                    )
            # Rename only when complete: an interrupted build never owns the real name.
            c.execute(sa.text(f'ALTER DATABASE "{tmp}" RENAME TO "{name}"'))
            return name
        finally:
            c.execute(sa.text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})


def clone(template_name: str, target: str) -> None:
    with admin_engine().connect() as c:
        _create(c, target, template_name)


def drop(target: str) -> None:
    assert target.startswith("it_")
    with admin_engine().connect() as c:
        c.execute(sa.text(f'DROP DATABASE IF EXISTS "{target}" WITH (FORCE)'))


def clean() -> None:
    current = f"{TEMPLATE_PREFIX}{key()}"
    with admin_engine().connect() as c:
        names = [
            r[0]
            for r in c.execute(
                sa.text("SELECT datname FROM pg_database WHERE datname LIKE 'it\\_%'")
            )
        ]
        for n in names:
            if n.startswith(WORKER_PREFIX) or (n.startswith(TEMPLATE_PREFIX) and n != current):
                c.execute(sa.text(f'DROP DATABASE IF EXISTS "{n}" WITH (FORCE)'))
                _log(f"dropped {n}")
    if CACHE is not None and CACHE.is_dir():
        for f in CACHE.glob(f"{TEMPLATE_PREFIX}*.dump"):
            if f.stem != current:
                f.unlink()


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "template"
    if action == "key":
        print(f"{TEMPLATE_PREFIX}{key()}")
    elif action == "template":
        print(template())
    elif action == "clean":
        clean()
    else:
        raise SystemExit(f"Unknown action: {action}")
