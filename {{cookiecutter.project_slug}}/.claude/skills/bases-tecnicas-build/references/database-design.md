# Database design — practices and review checklist

The schema outlives the code and every agent builds on it, so it is designed once, in
the foundation, and reviewed against this list before the feature waves start. Written
for PostgreSQL; the reasoning carries to other engines.

Contents: modelling · keys · types · constraints · states and history · tenancy and
security · indexes and queries · concurrency · migrations · volume · naming ·
checklist

## Modelling
- Model the domain, not the screens: one table per entity, relations as foreign keys.
- Third normal form by default: every fact lives in one place. Denormalise only for a
  measured reason, with a single writer and a way to check it (a stored balance is
  updated in the same transaction as the movement that changes it, guarded by a
  `CHECK`, and reconcilable from the movements by a query).
- Many-to-many is a table with its own primary key and, usually, its own attributes.
- Catalogs that an administrator edits are tables; value sets that change only with a
  release are enums in code mirrored by a `CHECK`.

## Keys
- A surrogate primary key on every table (UUID or identity); never a business value.
- Business identifiers (card number, folio, RUT, email) are `UNIQUE` constraints, scoped
  by tenant where the product is multi-tenant.
- Every relation is a declared foreign key with an explicit `ON DELETE` (`RESTRICT` for
  business data; cascade only for rows that have no meaning without their parent).

## Types
- Money: integer minor units or `NUMERIC`, never floating point. One currency per
  column; name it if there can be more than one.
- Instants: `timestamptz`, stored in UTC, converted at the edge. Calendar dates: `date`.
- Text with a business limit gets a length `CHECK`. No "stringly typed" numbers or dates.
- `JSONB` only for payloads the application never filters, joins or reports on (raw OCR
  output, a provider's response). Anything queried is a column.
- Booleans only for two-valued configuration. A "status" is never a boolean.
- `NOT NULL` is the default; a nullable column needs a reason, and NULL never carries a
  business meaning ("pending", "not applicable") — that is a state.

## Constraints: the last line of defence
The database rejects what the application should never write, because one day some
code path will try:
- `CHECK` for ranges and coherence: amounts ≥ 0, balance ≥ 0, end ≥ start.
- `UNIQUE` for every identifier a user would search by.
- Partial unique indexes for "at most one open X per Y" (one open rendición per card:
  unique on `(tarjeta_id)` `WHERE estado IN (...)`).
- `CHECK` on every `estado` column listing its allowed values.

## States and history
- One `estado` column per life cycle, `NOT NULL`, constrained. Never derive a status
  from nulls, booleans, dates compared at read time, or counts.
- Timestamps record when a transition happened; the state says whether it happened.
- Every transition writes an append-only history row (who, when, from, to, why,
  reference). Append-only is enforced by a trigger that rejects `UPDATE` and `DELETE`,
  not by convention.
- No hard deletes of business records and no `deleted_at`: voided, replaced and
  cancelled are states. Every row carries `created_at` and who created it.

## Tenancy and security
- The tenant column is on every tenant table, leads its unique constraints and
  composite indexes, and is enforced by row-level security; the application role has
  no `BYPASSRLS`. Migrations run as a separate owner role.
- Least privilege per role. Passwords hashed with a slow hash; tokens stored hashed;
  secrets never in tables.
- Store the minimum personal data. For vulnerable people, a code instead of a name.
- Files live in object storage; the database keeps metadata, the hash and the key.

## Indexes and queries
- An index for every foreign key and for every filter and sort that a list, report or
  job uses. Composite indexes ordered as (tenant, equality filters, sort column).
- Partial indexes for the hot subset (open states), so they stay small.
- Do not index what nothing queries: every index is paid on each write.
- Every list is paginated; deep lists use keyset pagination. No `SELECT *`, no N+1 —
  join or batch. Full-text search uses a `tsvector` column with a GIN index.
- Heavy aggregates read summary tables or materialised views refreshed by a job whose
  run state is persisted.
- Verify with `EXPLAIN (ANALYZE, BUFFERS)` at the target volume plus headroom, as the
  application role (RLS changes the plan). A sequential scan on a large table in a
  request path is a defect.

## Concurrency and integrity
- One transaction per use case. Changes that must agree (balance and movement, state
  and history) commit together or not at all.
- Protect read-modify-write on money and counters: `SELECT … FOR UPDATE` or a version
  column checked on update.
- Gap-free folios come from a counter row locked in the transaction, not from
  `MAX()+1` and not from a sequence (sequences leave gaps).
- Retries and bulk loads are idempotent: a unique key on the natural identifier makes
  a repeated request fail cleanly instead of duplicating.

## Migrations
- The migrations are the source of truth; the ORM models mirror them.
- Versioned, reviewed, never edited once applied. A fresh database must build from zero.
- Changes on live data go expand → backfill in batches → contract; adding a `NOT NULL`
  column or an index on a big table is planned, not improvised.
- Each migration says how to undo it, or states plainly that it cannot be undone.
- Several agents adding migrations in parallel leave several heads; one merge revision
  at integration, then a test that the graph has one head and that the models show no
  drift against a database built from empty.
- Keep revision ids short: Alembic's `alembic_version.version_num` is `varchar(32)`, and
  a longer id makes the final version write fail, which rolls back the whole upgrade
  in the same transaction. Add a unit test on the length.
- Do not trust each migration to have followed the checklist: write integration tests
  that read the catalogue and assert it for the whole schema — every tenant table has
  RLS enabled and forced with a policy, every state column has a `CHECK` equal to its
  enum, every foreign key has an index, every history table rejects `UPDATE`/`DELETE`.
  They catch what ten agents each forgot once.

## Money identities
Money split across modules (spent, returned, transferred, balance) drifts: one module
counts rejected expenses as spent, another counts a reissued card's amount twice. Write
the identity once in the spec — for example *initial = accepted spending + returned +
transferred out + balance* — enforce it with a `CHECK` on the row that holds the
figures, and ship a reconciliation report that recomputes every account two ways
(business records and movement history). Zero differences on the demo and volume data
is a gate.

The identity holding per row does not stop screens from disagreeing. In the gift-card
build the home page, three reports and the reconciliation each summed a different set
of cards (cancelled cards in the count but not the amount, reissued cards counted
twice) under similar labels. So:
- Define every total and every count once, in the domain, by name: the formula and
  which states it includes or excludes. Every screen, report, export and custom-report
  measure reads it through shared query code; no copied SQL with its own filter.
- One label per definition. A screen that needs a different figure gives it a
  different name.
- The info box of each figure says, in one sentence, what it counts and what it leaves
  out, served by the backend from the same definition.
- An integration test computes each total at national, regional and unit scope from
  every place that shows it and asserts they are equal.

## Volume and retention
- Size for the stated volumes plus the required headroom and load that amount before
  calling it done.
- Partition only on measured need (append-only logs by month are the usual case).
- Retention is data: a date per document or record class, and a job that applies it.
- Backups are restored at least once; an untested backup is a hope.

## Naming
- `snake_case`, one language for domain terms, the same word for the same concept
  everywhere. Foreign keys `<table>_id`. Constraint prefixes `pk_`, `fk_`, `uq_`,
  `ck_`, `ix_`. Table names singular or plural — whichever the project uses, uniformly.

## Checklist before the feature waves
- [ ] Every table: surrogate PK, tenant column, `created_at`; no nullable column
      without a reason.
- [ ] Every relation is a foreign key with an explicit `ON DELETE`, and is indexed.
- [ ] Every identifier is `UNIQUE` (per tenant); "one open X per Y" is a partial unique
      index.
- [ ] Every status is an `estado` column with a `CHECK`; no status boolean, no
      `deleted_at`.
- [ ] Money is integer or `NUMERIC` with `CHECK (… >= 0)`; instants are `timestamptz`.
- [ ] History tables exist for every life cycle and reject `UPDATE`/`DELETE`.
- [ ] RLS is on for every tenant table and proven by a test as the application role.
- [ ] Every filter and sort in the screen map has an index; plans checked at volume.
- [ ] Folios are gap-free under concurrency (tested with parallel writers).
- [ ] A fresh database builds from the migrations and the seed runs twice unchanged.
- [ ] The schema is documented: entity diagram and the state catalog.
