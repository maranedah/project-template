# PROJECT_NAME

<!-- FILL: one line — what this project does. -->

## Golden rules

1. Never restate documented facts — link them. SSOTs: `.env.example` (env vars),
   `docker-compose.yml` (topology), `Makefile` (commands), `docs/04-findings/` (rationale),
   `frontend/src/api/types.ts` (API contract).
2. Every task: own `feat/T-NNNN-slug` branch off `develop`, finished via `/finish-task`
   (tests ∥ + build + e2e + minimal permissions + green Actions run). Never push to `main`.
3. Every benchmark/measurement → `docs/04-findings/benchmarks/<constraint>.md`.
   Every optimization compares ≥2 approaches there before shipping.
4. Tests are `unittest.TestCase` classes; run `make test` (pytest -n auto, parallel).
5. Fit model to task: spawn cheap subagents for simple subtasks; give each only the
   task file's "Context docs" list (see docs/05-guidelines/01-development.md).
6. No implicit state: every life cycle is an explicit `estado` enum with guarded,
   recorded transitions, in backend and UI alike (`.claude/rules/`); audit with
   `/infrastructure-reviewer`.
7. Speed is a requirement, measured on every change: `make test` and
   `make test-integration` each finish in under 1 minute locally (wall clock, test-data
   template already built; a cold template build stays under 90 s), and a push to
   `develop` reaches a green post-deploy smoke test in under 3 minutes. A change that
   breaks either target is not done: profile first, fix the cause, and record the times
   in `docs/04-findings/benchmarks/time.md`. How: `docs/03-technical/05-deployment/01-cicd.md`
   (Fast path) and `docs/03-technical/07-e2e-validation/04-integration-tests.md`.

## Task router — read ONLY the listed docs

| Task | Read first |
|---|---|
| Add backend feature | docs/03-technical/01-project-organization/01-repo-layout.md + the task file in docs/02-planning/tasks/current/ |
| Add data entity | docs/03-technical/03-data-definition/01-schema.md + 02-validation-rules.md |
| Fix bug | backend/var/log/*-errors.log + docs/04-findings/00-index.md (known bugs) |
| Debug an error | backend/var/log/*-errors.log first — timestamped, errors only |
| Frontend/UI work | 01-repo-layout.md + docs/03-technical/06-constraints/01-budgets.md |
| Connector work | docs/03-technical/01-project-organization/02-connectors.md |
| Deploy / CI change | docs/03-technical/05-deployment/01-cicd.md (+ 02-terraform.md if infra) |
| Benchmark / optimize | docs/03-technical/06-constraints/01-budgets.md + docs/04-findings/benchmarks/ |
| Plan new work | docs/02-planning/00-index.md |
| Write devlog | /write-devlog |
| Weekly update | /weekly-update |
| Reel (show a feature/mechanic) | .claude/skills/feature-reel/SKILL.md |
| Trailer / narrated video | .claude/skills/marketing-video/SKILL.md |
| UX study (simulated users rate the app, testers file issues) | .claude/skills/ux-study/SKILL.md |
| Build a project from a tender / requirements PDF (bases técnicas) | .claude/skills/bases-tecnicas-build/SKILL.md |
| Build from any requirements, in stages with subagents | /staged-build |
| Architecture + explicit-state audit | /infrastructure-reviewer |
| UI audit and fixes | /ui-optimize |
| Personas use and score the app | /persona-eval |

Never read `docs/02-planning/devlog/` or `docs/03-technical/09-marketing/` for coding
tasks — largest prose, zero engineering signal.

## Commands

`make up | down | test | lint | e2e | build | verify` — defined once, in the Makefile.
Slash: `/finish-task` `/review-pr` `/write-devlog` `/weekly-update` `/staged-build`
`/infrastructure-reviewer` `/ui-optimize` `/persona-eval`.
