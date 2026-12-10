# Benchmarks: Memory

Read this when: measuring this constraint or checking existing numbers. Append-only —
newest section on top. Budgets live in
[../../03-technical/06-constraints/01-budgets.md](../../03-technical/06-constraints/01-budgets.md).

How to measure: docker stats --no-stream · /usr/bin/time -v <cmd> (Maximum resident set size)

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

## 2026-12-10 — Parallel browsers for personas and e2e (TrazaCard, 16 GB / 16 cores)

**Context**: persona rounds and the e2e suite were capped at 2 browser sessions; how far
can they go in parallel on a 16 GB laptop with the whole stack (≈1.3 GB) running?
**Method**: Chrome PSS = sum of `Pss` in `/proc/<pid>/smaps_rollup` over the Chrome
process tree, sampled every 5 s; `free -m` available; `docker stats`. Persona wave =
scripted journeys (Inicio, filtered list, detail, export, form opened and cancelled),
300 s per run, one Playwright context per user in one shared headless Chrome. e2e =
`pytest-xdist --dist loadfile`, one reused lean Chrome per worker.

| Setup | Memory | Speed / result |
|---|---|---|
| Headless Chrome, login page, 1 tab / 10 tabs (one profile) | 405 / 560 MB | tabs share login: not usable for personas |
| Persona wave, 1 context | 651 MB mean, 879 peak | nav p50/p95 222/360 ms, 0 errors |
| Persona wave, 5 contexts | 1 657 mean, 2 106 peak | 200/348 ms, 0 errors |
| Persona wave, 10 contexts | 3 229 mean, 3 884 peak; min available 2.6 GB | 228/437 ms, 0 errors; API CPU peak 121 % |
| e2e serial (before) | one new Chrome per test | 128 tests ≈ 25 min |
| e2e 6 workers (≈700 MB peak per worker) | min available 2.1–2.9 GB | 128/128 in 2:17–2:51 |
| e2e 8 workers | min available 2.6 GB | 2:28: no faster (bounded by the longest module, ≈87 s) |

**Decision**: personas run in one wave of up to 10 contexts (8 if e2e runs at the same
time), budget 0.4 GB per context plus 2 GB free; e2e runs with 6 workers and a `serial`
marker for tests touching global state. The API runs 4 uvicorn workers (no process-memory
state). A browser context, not a tab, isolates logins; each context gets its own
renderer process, so the per-persona cost is the app page, not Chrome itself.
