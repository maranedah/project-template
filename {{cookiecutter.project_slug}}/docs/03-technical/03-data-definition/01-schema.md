# Data schema

Read this when: adding or changing a data entity.

## Entity diagram

```mermaid
erDiagram
    ITEMS {
        int id PK
        string name
        string source "mandatory - where the datum came from"
        datetime created_at
    }
    JOBS {
        int id PK
        string kind
        string status "queued|leased|done|failed"
        datetime lease_until
        int attempts
    }
    AUDIT_LOG {
        bigint id PK
        datetime ts
        string actor_id "nullable; actor_name copied at write time"
        string action "entity.verb"
        string entity
        string entity_id
        jsonb before_after "before, after, detail"
    }
    TASK_RUNS {
        bigint id PK
        string task
        string cadence "1m|5m|15m|1h|1d"
        string status "running|completed|failed"
        datetime started_at
        datetime finished_at
    }
    %% FILL: add real entities and relations
```

`audit_log` is append-only (trigger rejects UPDATE/DELETE/TRUNCATE) and `task_runs` records
each periodic execution; both ship in migration 0003
([../04-architecture-definition/04-audit-states-tasks.md](../04-architecture-definition/04-audit-states-tasks.md)).
Every life cycle column (`status`, `estado`) has a `CHECK` on its values and a
`TransitionTable` in the domain.

## Objects summary (JSON)

One canonical example per entity — the shape, not the schema DDL:

```json
{
  "item": {"id": 1, "name": "example", "source": "api:example", "created_at": "2026-08-13T12:00:00Z"}
}
```

## Definition of "wired in" — the N-places checklist

An entity is implemented only when ALL rows are done (add rows as the project grows):

| # | Where | What |
|---|---|---|
| 1 | `backend/db/migrations/versions/` | migration creating the table (with `source`) |
| 2 | `backend/app/domain/models.py` | frozen dataclass |
| 3 | `backend/app/infrastructure/persistence/repositories.py` | Sql + InMemory repositories |
| 3b | `backend/app/application/` | use case records `AuditService.record` per mutation; life cycles get a `TransitionTable` |
| 4 | `backend/app/infrastructure/api/routes.py` | endpoints + schemas |
| 5 | `frontend/src/api/types.ts` | mirrored type |
| 6 | [02-validation-rules.md](02-validation-rules.md) | validation row |

## Expected intuitions

<!-- FILL before building: what you expect the data to look like (ranges, volumes,
distributions). Check reality against this after first ingestion; surprises → finding. -->
