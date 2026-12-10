# /staged-build — from a requirements document to a verified, demo-ready product

Deliver the requirements in `$ARGUMENTS` (brief, PRD, tender; file + pages or text) as
a working, tested, demonstrable app, in stages, delegating each part to subagents.

Process SSOT: `.claude/skills/bases-tecnicas-build/` — `references/stages.md` (stages
0–10), `spec-template.md`, `briefs.md`, `evidence.md`; defaults in `SKILL.md`. For a
tender PDF invoke the skill itself. This file only maps that process onto this repo.

| The process produces | Here it lives in |
|---|---|
| Product paragraph, scope, roles | docs/01-project-definition/01-problem-and-scope.md |
| Personas + journeys by role (skill's J-NN) | docs/01-project-definition/02-workflows.md (W-NN) |
| Requirements register + compliance matrix | docs/01-project-definition/03-success-criteria.md (split by section if >120 lines) |
| Feature descriptions | docs/02-planning/features/planned/F-NNNN-slug.md (list the requirement IDs) |
| Stage plan and agent briefs | docs/02-planning/tasks/current/T-NNNN-slug.md — the task file IS the brief |
| Domain model, state catalog, rules | docs/03-technical/03-data-definition/01-schema.md + 02-validation-rules.md |
| Screens, contracts | docs/03-technical/02-solution-definition/01-overview.md, frontend/src/api/types.ts |
| Performance check | docs/04-findings/benchmarks/time.md |
| Personas | `.claude/skills/ux-study` via `/persona-eval` |
| Demo video | `.claude/skills/feature-reel` or `marketing-video` |
| Manuals, demo access | docs/06-how-to-use/ |

Rules that cost real time when skipped (details in `references/stages.md`):
- Write personas and journeys by role before the features (`spec-template.md` §3b):
  feature areas become agents, journeys cross them, and the costly defects sit on the
  seams. The foundation turns each journey into a pending e2e test; each area agent
  makes its steps pass; the manual is generated from the journeys (§2, §4, §5, §6b).
- Run a short persona round (`/persona-eval journey=J-NN`) as soon as the first journey
  passes, not only at the end (§5).
- Pin the compose network to a subnet no local network uses; overlap with the LAN
  makes every published port hang (§1).
- After the last feature wave, a read-only compliance audit exercises every
  requirement in the running app before integration (§5b).
- Split integration: backend, frontend, then manuals; the backend agent stops and
  reports once the clean dataset and one-command rebuild are proven (§6, §6b).
- Run the whole e2e suite only twice when written and once after a fix round; every
  other run is `pytest --lf` or test ids (§7).
- Time budget: aim for the target table in `docs/04-findings/benchmarks/time.md`
  (≈9–12 h active for a tender-sized product; the first run took ≈21 h). At the end,
  measure the run the same way and add a dated section there.
- Usage limits are account-wide: every agent stops together and nothing resumes by
  itself; resume each agent with what you observed, never start a new one (Running).
- At 95 % of the 5-hour quota (status line file `~/.claude/state/rate-limits.json`),
  stop all agents at a safe point, write the resume note, schedule a check-in just
  after the reset, and resume the same agents then (Running).
- The seed obeys the app's own rules and seeds every hand-off at both sides; most
  first-round persona blockers were demo data, not code (`demo-data.md`). Reference
  data (holidays, budget codes, territorial codes, prices) comes from official public
  sources with provenance; people, institutions and companies stay invented.
- Before the personas, check the pre-persona list: one definition per total, reasons
  visible on disabled actions and rejections, parent transitions guarding children,
  kit focus and wrapping, PDFs that never cut identifiers, read access for evaluator
  roles (§7).
- Name the Chilean integrations the requirements imply (ClaveÚnica, FirmaGob attended
  and unattended, outbound and inbound mail, storage); each gets a faithful fake, a live
  verifier and docs from official sources (`references/integrations-chile.md`).
- Parallel agents: each owns named files; commits use explicit paths only; `flock` around
  docker and browser jobs; one agent pushes; you relay between agents (`stages.md`,
  Running the process).
- Speed targets are acceptance criteria, measured: local tests under 1 min, push to smoke
  under 3 min; profile before optimizing (`stages.md` §7).
- A secret pasted in chat is rotated right away, then the work continues.

Repo rules that override the skill's defaults:
- New project: generate it with cookiecutter from project-template, then follow `.claude/INIT.md` (git, GitHub, secrets).
- One task = one `feat/T-NNNN-slug` branch, closed with `/finish-task`. Parallel
  agents each work in their own git worktree; merge to `develop` only after the gate.
- No hot reload in any service (docs/04-findings/0001-no-hot-reload-in-compose.md).
- Docs: nothing at `docs/` top level, ≤120 lines, "Read this when" header;
  `python docs/lint_docs.py` after adding files.
- Model per subtask: docs/05-guidelines/01-development.md.
- After the build: `/infrastructure-reviewer`, `/ui-optimize`, `/review-pr`.
