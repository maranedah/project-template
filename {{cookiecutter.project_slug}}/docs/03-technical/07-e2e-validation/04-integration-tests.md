# Integration tests on a seeded template database

Read this when: adding database-backed tests (RLS, constraints, reports at volume), or
when `make test-integration` or its CI job is slow.

Tests that need a migrated, seeded database must not seed per session: in TrazaCard the
session seed fixture took 500 of 560 s and the tests themselves 60. Seed once into a
template, clone it per worker. The template ships this as `backend/tests/integration/`
(`prepare_db.py`, `conftest.py`, `seed.py`, tests marked `integration`).

Run: `make test-integration` (needs `docker compose up -d db`; without Postgres every
integration test is skipped with a message, and `make test` never runs them: pytest
deselects the `integration` marker by default). `make it-key` prints the template name.
Measured on the bare template: cold template 6 s, warm 2 s (target: under 1 min, see
[../../04-findings/benchmarks/time.md](../../04-findings/benchmarks/time.md)).

## Pattern

1. **Key.** `prepare_db.py key` hashes everything that decides the template: migrations,
   `app/`, `seed.py`, the pins (`pyproject.toml`, `requirements.txt`, `alembic.ini`) and
   `SEED_SETTINGS` (below). Twelve hex chars name the template `it_tpl_<key>`. If your
   seed is relative to "today", add the date to the hash.
2. **Build into a temp DB, rename on success.** Create `<template>_b`, run
   `alembic upgrade head`, seed, **`ANALYZE`**, then `ALTER DATABASE ... RENAME TO
   <template>`. An interrupted build never leaves a half-seeded template under the real
   name. A Postgres advisory lock serializes builders, so xdist workers that start
   together build once and the rest find it. Add `alembic check` once models drive
   migrations.
3. **Clone per worker.** The session fixture `database_url` in `conftest.py` runs
   `CREATE DATABASE it_w_<worker> TEMPLATE <template>` (retrying: a template cannot be
   copied while another worker copies it) and drops it at the end. Only names starting
   with `it_` are ever touched; `APP_TEST_OWNER_URL` is the role that may create them.
4. **ANALYZE the template.** Clones inherit planner statistics; without them the
   planner chose a nested-loop semi join and one audit query test went from 0.7 s to 18 s
   (TrazaCard). Run `ANALYZE` after seeding and after any `pg_restore`: a dump carries no
   statistics.
5. **Cache in CI.** With `APP_IT_CACHE=<dir>` the template is also `pg_dump -Fc --no-owner`
   into that directory, cached under `it-pg<major>-<key>` (`actions/cache/restore` before,
   `cache/save` after a miss). A hit restores in seconds with `pg_restore` (then
   `ANALYZE`); only a miss seeds (see [../05-deployment/01-cicd.md](../05-deployment/01-cicd.md)).
   Roles the dump's grants refer to must exist before the restore.
6. **Cleanup.** `prepare_db.py clean` drops worker DBs, stale templates and old dumps.

What the tests cover (add yours the same way: marker, `engine` fixture, unique names, no
reliance on test order): the audit log (round trip, filters, trigger rejects UPDATE/DELETE/
TRUNCATE), `task_runs` (runner, prune, CHECK constraint) and the job queue (`SKIP LOCKED`,
lease expiry, attempts, guarded transitions).

## Postgres client tools match the server

Run `pg_dump`/`pg_restore` from the `postgres:<major>` image, never the runner's or the
host's. The runner's client is newer: its archives are unreadable by an older client and
it emits parameters an older server rejects. In CI, wrap them:

```bash
printf '#!/bin/sh\nexec docker run --rm --network host --user %s -v "%s:%s" postgres:16 %s "$@"\n' \
  "$(id -u):$(id -g)" "$GITHUB_WORKSPACE" "$GITHUB_WORKSPACE" pg_dump > ~/pg16/pg_dump
```

(same for `pg_restore`; add `~/pg16` to `$GITHUB_PATH`). Locally the compose `db` image
already is the right version.

## Seed size and a light renderer

The template does not need the demo's volume. A seed-size setting (`SEED_SETTINGS` in `prepare_db.py`; TrazaCard: `<APP>_SEED_TARJETAS`)
and a seed-only light PDF renderer (`<APP>_SEED_PDF=ligero`: plain Helvetica text, no
tables, QR or embedded fonts; `services/seed/pdf_ligero.py`) cut the cold seed from 463 s
to ~27 s. Rules:

- Pick the smallest size with which every test passes (TrazaCard: 100 cards; 59 failed
  the 12-month report test) and keep it in one dict used by the key, so changing it
  rebuilds the template.
- The app never imports the light renderer, and the demo and volume seeds leave both
  settings unset: full volume, real renderer.
- Dev deploys may set a smaller size too (the seed job's variable), as a cost choice.

## Seed idempotency

A seed that is rerun (deploy job, `make seed`, a second CI step) must not collide with
itself. TrazaCard made ids reproducible by replacing `uuid4` with a seeded sequence during
the seed (`seed/determinismo.py`), so verification codes could be cited in documents. A
rerun re-creates a few rows (job runs); with the seeded sequence they got the ids of the
previous run, and the third run failed on `pk_ejecucion_tarea`. The fix: apply the
deterministic sequence only when the demo organization does not exist yet; later runs use
real randomness. General rule: deterministic ids are for the first, empty-database run.
Test it by running the seed three times.

## Parallelism: measure it

Private-repository GitHub runners have 2 vCPU. Do not assume `-n auto`: TrazaCard measured
`-n 4` best locally (the Makefile's `UNIT_WORKERS`/`IT_WORKERS`, more did not help) and
`-n auto` worse; on the 2 vCPU runner the unit job runs `-n 2`. Shard CI by cost: the one
test as slow as all the others combined gets its own runner (`-n 0`), the rest share
another with `--dist loadfile`. Record the numbers in
[../../04-findings/benchmarks/time.md](../../04-findings/benchmarks/time.md).

## Profile before optimizing

Before tuning tests, time the phases (`pytest --durations=20`, timestamps around fixtures
and the seed). The slow part is usually setup, not the tests. Targets (local `make test`
under 1 min; push to smoke under 3 min) are in
[../05-deployment/01-cicd.md](../05-deployment/01-cicd.md).
