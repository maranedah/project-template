# Specification template — `docs/SPEC.md`

Write it for a capable engineer who has never seen the tender or the codebase. It is
both the description of the features for the user and the brief every agent reads, so
it has to be complete and unambiguous, and short enough to be read in full.

```markdown
# <Product> — Functional specification

Source: <document, chapter, pages>. Every requirement has an ID (<scheme>). A
requirement is done only when its row in docs/TRAZABILIDAD.md can be demonstrated.

## 1. Product in one paragraph
Who uses it, for what, and what "complete trace" means here.

## 2. Organisation model
Tenant, units and their hierarchy, where users belong, how data scope derives from it,
any group whose data needs special care.

## 3. Roles, personas and permissions
Table of roles (code, name, typical scope) · the permission codes · role → permissions ·
the demo users, one per role, placed so a full flow can be shown end to end.
### 3.x Personas
About ten one-paragraph sheets covering every role: goal, what they do each week,
device, digital skill (both ends of the range), one accessibility need, one sceptical
evaluator. They shape the journeys below and are reused unchanged by the persona stage.

## 3b. Journeys by role (the backbone)
The work people do, end to end, across feature areas — written before any feature
entry. One journey per real task (J-NN): persona and role · trigger · numbered steps,
each naming the screen, the action and the role doing it (hand-offs between roles are
steps too) · the expected result the user sees, including the state shown · the
mistakes the app must stop and the message it shows · the requirement IDs it covers.
Example step: "3. (revisor) Revisión → opens the rendición → «Observar» on one expense
with a reason → the rendición shows «Observada» and the rendidor gets a notification."
Name screens and actions, not exact labels or layout; those settle during the build.

## 4. Domain model
One subsection per aggregate: fields, the state machine drawn as transitions, the
rules that can never be broken (e.g. a balance never goes negative), the history
table that records every transition.
### 4.x Explicit states (binding)
The rule, then the full state catalog: entity · field · values.

## 5. Features — mandatory requirements
One subsection per section of the bases. One entry per ID:
- **<ID> <short name>.** What the user can do, with which data, under which rules and
  validations, what gets recorded, what document or notification it produces, and the
  journeys (J-NN) that use it.

## 6. Features — desirable
Table: ID · feature · points (when the scoring table is known; order by points) · how
it is met (and "equivalent" where it is not met as written) · external dependency.

## 7. Screens
Navigation groups, then route → content. Every requirement must be reachable here.

## 8. UI rules (binding)
The user's rules first, verbatim in spirit; then the defaults: one primary action,
feedback for every action, named states, formats, accessibility, test ids.

## 9. Cross-cutting contracts
Identity endpoint shape · list/pagination contract · error body · exports · files ·
what every mutation records · the shared time/calendar helper.

## 10. Non-functional
Architecture constraints, quality gates, volumes and headroom, availability, security,
the performance budget (every view usable in < 500 ms at volume; endpoint p95), and
the database rules the schema must pass.

## 11. Demo data
Counts and variety needed so every item of the video checklist can be shown in seconds.

## 12. Traceability
Where the matrix lives and who fills it.
```

## What makes a feature entry good enough

Compare:

- Weak: "3.2-b Carga masiva. Permite cargar tarjetas desde Excel y CSV."
- Good: "3.2-b Bulk registration from Excel and CSV. Three steps: upload (.xlsx or
  .csv, template downloadable) → validation preview, row by row, valid or error with
  the reason (duplicates inside the file and against the database, unknown supplier,
  invalid amount or date) → confirm. Only valid rows load; the error rows download as
  a file to fix. Each load is a batch with its own state and history."

The good one tells an agent what to build and tells a tester what to check, without
dictating how to code it.

## Why journeys come first
Feature areas mirror the tender's sections and become one agent each; users cross
them. When the spec is written by area only, nobody owns the seams, and the defects
that matter sit there: a home page linking to a screen the role cannot open, a card in
transit the destination cannot see, a button the screen offers and the API refuses,
two modules computing the same total two ways. A journey names, step by step, which
role presses what on which screen and what it must see — so those mismatches show up
on paper, and the same text later becomes the acceptance tests and the manual.

Length is a cost every agent pays on every read. Three or four sentences per ID is
usually enough; a rule shared by many entries (history on every state change, exports
in Excel and PDF) is written once in §9 and not repeated. If the spec passes about
8,000 words for a 150-line register, look for repetition before adding more.

## Checks before moving on

- Every ID of the register appears exactly once in §5–6 (near-duplicates may share an
  entry but both IDs are named).
- Every requirement a user performs is covered by at least one journey; every journey
  step is allowed by the role's permissions in §3 and reaches a screen in §7.
- Every hand-off between roles appears in a journey (who is notified, where the work
  waits for them).
- Every state a user would call a "status" is in the catalog of §4.x.
- Every screen in §7 has a permission, and every permission is granted to some role.
- Nothing in §5 depends on data that §11 does not seed.
