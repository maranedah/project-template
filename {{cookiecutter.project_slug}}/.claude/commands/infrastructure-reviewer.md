# /infrastructure-reviewer — hexagonal, service-boundary & explicit-state audit

Strict architecture audit of the whole codebase. Rules of record:
`.claude/rules/backend.md`, `.claude/rules/frontend.md`. Report `file:line — problem — fix`.

1. Manually verify what linters cannot:
   - **Ports** are Protocols in `domain/ports.py` importing only domain; no adapter
     type leaks through them; every adapter has its offline twin.
   - **Use cases** (`application/`) receive ports by constructor injection and do no
     I/O of their own; nothing outside `composition.py` / `worker.py` builds adapters.
   - **Driving vs driven**: API routes and the worker loop are driving adapters;
     DB / HTTP / queue clients are driven adapters behind ports.
   - **Persistence ≠ domain**: storage types stay in `infrastructure/persistence`;
     repositories map to and from domain models.
   - **Contract**: `routes.py` schemas and `frontend/src/api/types.ts` match 1:1.
2. Atomic placement in the frontend (atoms → molecules → organisms → templates → pages).
3. God-objects, dead code, ports with no implementation or no caller.
4. Optimizations: N+1, unbatched I/O, missing pagination, redundant work. A claimed
   optimization needs its entry in docs/04-findings/benchmarks/.
5. **Explicit states — no implicit state anywhere.** A state is *implicit* when it must be
   deduced instead of read. Find every one and report it with the explicit model that
   replaces it.
   - **Detect** state inferred from: a nullable timestamp (`firmado_at IS NULL` = "pending");
     a combination of booleans (`activo` + `bloqueado` + `revocada`); a comparison at read
     time (`expira_at < now` = "expired", `saldo > 0` = "to refund"); a count or the existence
     of a related row; magic strings or free-text status; an `if/elif` ladder that
     re-derives the same condition in several places; status computed in the frontend
     from raw fields; process memory (module-level mutables, in-memory caches or queues
     used as source of truth, job progress held in a variable); behaviour that silently
     changes when an env var is unset.
   - **Require**: one `estado` field typed by a `StrEnum` per life-cycle entity, as the
     single source of truth for queries, guards, reports and badges; every state with a
     name, a display label and a colour in one central map per layer; every transition a
     named domain method with a guard that raises on illegal moves and records who, when,
     from, to and why; time-driven conditions (expired, overdue, SLA breached)
     materialised as transitions by a scheduled job; timestamps that say *when*, never
     *whether*; booleans only for two-valued configuration with no transitions; persisted
     run state for jobs, bulk loads, backups, OCR and outbound deliveries.
   - **UI**: every data region renders a named state (cargando, vacío, sin resultados,
     error, sin permiso, sin conexión) and every form one of (sin cambios, con cambios,
     guardando, guardado, error); hooks expose a discriminated-union status, not loose
     `loading`/`error` booleans; a disabled action says why.
   - **Output**: a table `entidad/componente — estado implícito (file:line) — cómo se deduce
     hoy — enum + transiciones propuestas — migración de datos necesaria`, ordered by risk
     (states that drive money, permissions or deadlines first). Then apply the fixes that
     are unambiguous; list the rest as proposals.

**Database design.** Audit the schema and the migrations against
`.claude/skills/bases-tecnicas-build/references/database-design.md` (its checklist at the end):
keys and foreign keys, types, constraints, `estado` checks, append-only history,
tenancy, an index behind every filter and sort, gap-free folios, migrations that
build from zero. Report each miss as `table.column — problem — fix`.

**View budget.** Every view usable in under 500 ms on the production build at volume
(`.claude/skills/bases-tecnicas-build/references/performance-budget.md`); run
`scripts/view_timing.py` from that skill and list every view over budget with its cause
(endpoint/query vs client waterfall/bundle).
