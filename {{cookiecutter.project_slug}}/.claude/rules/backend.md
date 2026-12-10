---
globs: ["backend/**"]
description: Backend conventions — auto-applied when backend files are touched.
---

# Backend rules

- Hexagonal, lint-enforced (`make lint`): `domain` imports nothing internal;
  `application` imports domain only; `infrastructure` implements `domain/ports.py`;
  ONLY `composition.py`/`worker.py` assemble adapters.
- New adapter = implement a Protocol from `domain/ports.py` + provide the offline
  twin (InMemory/Null) next to it. Tests use the twin.
- Every persisted datum has a `source` value: `file:` | `api:` | `url:` | `manual:`.
- No implicit state: every life cycle is one `estado` enum (single source of truth),
  changed only by named domain methods that guard the move and record who/when/
  from/to/why. Never deduce a status from a null timestamp, a boolean combination, a
  read-time comparison, a count or process memory; time-driven conditions (expired,
  overdue) are applied by a job. Jobs, bulk loads and deliveries persist their run state.
  Tool: `app/domain/states.py` (`TransitionTable`); each move returns a `Transition` the use
  case audits with `AuditService.record_transition`. Mutations of persisted entities call
  `AuditService.record`. Details: docs/03-technical/04-architecture-definition/04-audit-states-tasks.md.
- Time comes from the `Clock` port (never `datetime.now()` in a use case); periodic work is
  registered in `app/periodic.py`, never started from a bare thread or `sleep` loop.
- Deps: exact `==` pins in `requirements*.txt`; never `>=`. Bump + `make verify` in
  the same commit. Don't add deps to `pyproject.toml`.
- Tests: `unittest.TestCase` classes, offline by construction, parallel-safe
  (no shared state, no fixed ports/files). Run `make test`.
- Endpoints: schemas inline in `routes.py`, mirrored in `frontend/src/api/types.ts`
  in the same task. Domain errors raise `ValidationError` → 422 handler.
- Schema design follows .claude/skills/bases-tecnicas-build/references/database-design.md
  (keys, constraints, `estado` checks, append-only history, an index per filter/sort).
- DB access: batch queries, no N+1 (reviewers check); migrations are handwritten,
  numbered `NNNN_slug.py` in `backend/db/migrations/versions/`.
- New service = its own `logging.yaml` copy with `<service>-errors.log` filename.
