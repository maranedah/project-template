# Benchmarks: Time (backend + build + pipeline)

Read this when: measuring this constraint or checking existing numbers. Append-only —
newest section on top. Budgets live in
[../../03-technical/06-constraints/01-budgets.md](../../03-technical/06-constraints/01-budgets.md).

How to measure: hyperfine '<cmd>' · time docker compose build (cold+warm) · endpoint p95 via repeated curl -w '%{time_total}'

<!-- Entry format — copy for each run:

## YYYY-MM-DD — <what was measured>

**Context**: <why — task id, optimization question>
**Method**: <exact commands, reproducible>

| Approach | Result |
|---|---|
| A | |
| B | |

**Decision**: <which approach ships and why>
-->

## 2026-12-10 — Integration tests on a template database (core layer)

**Context**: porting TrazaCard's template-DB pattern into the cookiecutter (bare project:
11 tests over audit log, task runs, job queue).
**Method**: `make test-integration` (4 xdist workers, Postgres 16 in compose), cold = template
absent, warm = template present.

| Run | Wall time |
|---|---|
| Cold (migrate + seed 20 items + ANALYZE + 4 clones) | 9.2 s |
| Warm (4 clones only) | 2.0 s |
| `make test` (unit, 44 tests) | 2.6 s |

**Decision**: keep `ANALYZE` in the template build and after any `pg_restore`: clones inherit
planner statistics, and without them TrazaCard saw a 0.7 s query take 18 s.

## 2026-12-10 — Active time to build a product from a tender PDF (TrazaCard)

**Context**: first full run of `/staged-build` + `bases-tecnicas-build` on a real tender:
gift-card traceability app (≈146 requirements, 13 personas, 128 e2e tests, video, manuals).
Baseline for the "project in < 24 h active" goal.
**Method**: timestamps of user messages, agent spawns/completions and background jobs in
the session transcript (local time, wall clock). Idle gaps (quota stall, waiting for the
user) are listed apart and excluded from "active".

| # | Milestone | Active wall time |
|---|---|---|
| 1 | PDF → spec, plan, project copy | 0.25 h |
| 2 | Backend + frontend foundations (2 opus agents) | 2 h (+1.5 h idle: quota error, waiting for "keep going") |
| 3 | Stage 1: 6 module agents in parallel | 1.5 h |
| 4 | Stage 2 modules, UI kit, compliance, integration | 3 h (+6 days idle: 5-hour quota exhausted) |
| 4b | Cold restart of the stack after the gap | 1 h |
| 5 | Selenium e2e suite written after the build | 2 h |
| 6 | Fix batches before personas + missing hand-over step | 2.8 h |
| 7 | Persona round 1 (13 personas, 2 browsers at a time) + fixes | 4.2 h |
| 8 | Round-1 follow-up: seed, visual check, e2e triage, deploy | 1.75 h |
| 9 | Persona round 2 + fixes (avg 7.3/10) | 2.25 h |
| 10 | Persona round 3 + fixes (avg 7.8/10) | 2 h |
| 11 | Final deploy, manuals, full e2e, integration tests | 1 h |
| 12 | Demo video: 4 takes (rule changes broke it, encoding, speed) | 2 h |
| | **Total active** (+ 1 h quota pause; 6.8 calendar days) | **≈21 h** |

Where the time went, and the fix for next time:

| Sink | Cost | Fix |
|---|---|---|
| Quota exhausted mid-build | 6-day stall, 3 agents redone | Quota budget per stage; sonnet by default; side work after delivery |
| Waiting for the user between stages | ≈1.5 h | Approve the plan once, then run stage to stage; wake-up timer |
| Foundations from scratch | ≈3.5 h | Start from a ready template (auth, RLS, audit, UI kit, e2e, video) |
| Design gaps found by live personas (hand-over, implicit states, Inicio figures ≠ lists, seed) | ≈4–6 h of fixes over 3 rounds | Personas walk the journeys on the spec, in parallel, before the build |
| Persona rounds in series, 2 browsers | ≈1.5 h per round | One shared Chrome, one browser context per persona, up to 10 at once |
| Full e2e serially (25 min × ~6) + triage | ≈2.5 h | `pytest-xdist` (6–8 workers), targeted runs between gates |
| e2e written after the build | ≈1.5 h on the critical path | Write it during stages 1–2 from the journeys and `api.ts` |
| Fix batches caused regressions | ≈2 h | Each fix agent runs its affected tests; rehearse the video at each e2e gate |
| Video re-takes | ≈2 h | Fix 1× speed, length and encoding in the spec; recorder built on e2e helpers |
| Demo-data realism changed mid-round | ≈1 h | Decide data sources and realism in the spec |

Target with these fixes (same scope): ≈12 h active with 2–4 browsers, ≈9–10 h with
10 parallel contexts. Measured after the run: full e2e 25 min → 2:20 with 6 xdist
workers; persona wave of 10 fits in 3.9 GB (see memory.md).

| Phase | Hours |
|---|---|
| Spec, plan, personas + journeys, video spec; text walkthrough of journeys | 1.5 |
| Foundation from template | 0.5 |
| Modules in worktrees (≈6 in parallel), with e2e and video recorder alongside | 3.5 |
| Integration, merge, deploy, targeted e2e | 1 |
| Persona waves (10 contexts) + fixes, ×2–3 | 1.5–3 |
| Final gate (parallel e2e), manuals, video | 1–1.5 |

**Decision**: use the target table as the default time budget in `/staged-build`. Measure
every new project the same way and add a section here.
