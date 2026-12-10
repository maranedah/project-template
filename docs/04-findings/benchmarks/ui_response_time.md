# Benchmarks: UI response time

Read this when: measuring this constraint or checking existing numbers. Append-only —
newest section on top. Budgets live in
[../../03-technical/06-constraints/01-budgets.md](../../03-technical/06-constraints/01-budgets.md).

How to measure: view load with `.claude/skills/bases-tecnicas-build/scripts/view_timing.py` (budget <500 ms) · Selenium timing around click→visible result · chrome devtools performance trace · click budget: <1 s always, <300 ms when possible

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
