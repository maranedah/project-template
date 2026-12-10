# Audit log, explicit states, periodic tasks, clock

Read this when: recording who changed what, adding a life cycle (an `estado`), scheduling a
recurring job, or handling dates and business days.

## Audit log (append-only)

- `app/domain/audit.py`: `Actor(id, name)` (both optional; `Actor.system()` for jobs),
  `AuditEvent`, the `AuditLog` port, `snapshot()` (JSON-safe copy of an entity, drops keys
  containing `password`, `secret`, `token`, `hash`, `api_key`, `authorization`, `cookie`).
- `app/application/audit.py` `AuditService.record(actor, "item.create", "item", id, before=,
  after=, detail=)` stamps the time from the `Clock`. Action codes are `<entity>.<verb>`.
- Adapters: `SqlAuditLog` (table `audit_log`, migration 0003) and `InMemoryAuditLog`.
- The database rejects UPDATE, DELETE and TRUNCATE with a trigger (also for the table owner).
  In production a dedicated app role without those grants adds a second lock. The actor
  name is copied into the row: people get renamed, the log keeps what was true then.
- Audit rows carry no `source` column: the actor is the provenance.

## Explicit state machines

`app/domain/states.py`: one `StrEnum` plus one `TransitionTable(entity, enum, allowed)` per
life cycle (exhaustive: every state has an entry, empty = terminal). A domain method calls
`TABLE.transition(current, target, action="approve", reason=...)`, which raises
`InvalidTransitionError` (HTTP 409) or returns a `Transition`; the method returns the new
entity plus that record, and the use case persists it:
`audit.record_transition(actor, "job", job.id, transition)`. `Job` (`app/domain/models.py`)
and `TaskRun` (`app/domain/task_runs.py`) are the worked examples. Rules:
[../../../.claude/rules/backend.md](../../../.claude/rules/backend.md).

## Periodic tasks

`app/periodic.py`: `registry.register("name", Cadence.HOURLY, handler)` (cadences `1m 5m 15m
1h 1d`). `TaskRunner` writes one `task_runs` row per execution (running, then completed or
failed with the error; one failing task never stops the others). Two triggers, same runner:

| Where | Trigger |
|---|---|
| Local (compose) | `APP_SCHEDULER_ENABLED=true`: a thread in the API process |
| Cloud | one Cloud Scheduler job per cadence: `POST /tasks/periodic/{cadence}` with `Authorization: Bearer $APP_TASKS_TOKEN`; keep the scheduler flag `false` |

An empty `APP_TASKS_TOKEN` disables the endpoint (403). `build_task_runner` in
`app/composition.py` registers `prune_task_runs` (daily, keeps 90 days); other layers add
their task with one `register` call. Which cadences exist: `registry.cadences()`.

## Clock, pagination, business calendar

- `app/domain/clock.py`: `Clock` port, `SystemClock(APP_TIMEZONE)`, `FixedClock` for tests;
  instants are UTC-aware, `format_*` helpers show local time.
- `app/domain/pagination.py`: `PageParams`, `Page` (`?page&page_size&sort&dir`).
- `app/domain/calendar.py`: `BusinessCalendar.for_timezone(tz, holidays)`: business days and
  hours, deadlines, SLAs. Holidays are injected (no list shipped; they change yearly).

Tests: `backend/tests/core/` (offline) and `backend/tests/integration/`
([../07-e2e-validation/04-integration-tests.md](../07-e2e-validation/04-integration-tests.md)).
