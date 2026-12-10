---
name: bases-tecnicas-build
description: Build a complete, working, demo-ready software project from the technical requirements of a tender or procurement document delivered as a PDF — bases técnicas, licitación, resolución de compra, términos de referencia, pliego, RFP, RFQ or statement of work. Reads the pages named, turns every requirement into a traceable ID, writes a detailed feature specification and a staged plan, delegates the build to subagents by complexity, verifies it with end-to-end browser tests and simulated user personas, and produces the evidence a tender asks for (compliance matrix, demo access, demo video, manuals). Use this whenever the user hands over a requirements or tender PDF and wants the app built, says "implement the bases técnicas", "create an app that satisfies all the features in this PDF", "prepare the demo for this licitación", or asks for a spec, plan or compliance matrix derived from such a document — even if they never say "tender" or "skill".
---

# Build a project from bases técnicas

A tender is decided in three ways, and each one shapes how to work:

- **Mandatory requirements are pass/fail.** One missing item makes the offer
  inadmissible. So every mandatory line gets an ID and ends as something an evaluator
  can see working — nothing is "mostly covered".
- **Desirable features are scored.** Each one that genuinely works adds points. Do all
  that are feasible; for one that cannot be met as written, build the honest
  equivalent and say so.
- **Evidence is what gets evaluated**: a demo environment with fictitious data and a
  video of features that are really operative. Mock-ups do not count, so the app must
  run, and the video must show the real app.

You are the orchestrator. You read, specify, plan, brief, review and verify; the
feature code is written by the subagents you brief. The reason is context: a build
like this is far larger than one conversation, and your job is to keep the whole
picture — the requirement list, the contracts, the quality bar — while agents hold
the details of each part.

## Inputs

- **The PDF and the pages.** Map the document first (`scripts/pdf_pages.py info <pdf>`),
  then read with the Read tool (`pages`, at most 20 per call — it sees tables and
  scanned pages).
  - *The user named a range:* read exactly that. Tell them, with page numbers, which
    other parts matter (the official compliance annexes, the scoring criteria) and
    read those only once they agree.
  - *No range:* the whole document is yours to use. Read the technical chapter, the
    compliance annexes and the evaluation criteria (weights, points per desirable
    feature, budget ceiling, closing date), and say which pages you read and which
    you skipped.
- **Target directory and base project.** Start from the base the user names; else the
  project template; else the current repository.
- **`stop-after=<stage>`** (optional): stop after `spec`, `plan` or `foundation` so
  the user can review before the expensive part.
- **The user's own rules** in the request (UI preferences, models to use, what to
  record). They override the defaults here. Write them into the spec so every agent
  inherits them, not only the ones you remember to tell.

## Where the documents go

By default: `docs/SPEC.md`, `docs/PLAN.md`, `docs/CONTRACT_BACKEND.md`,
`docs/CONTRACT_FRONTEND.md`, `docs/TRAZABILIDAD.md`, `docs/DEMO.md`,
`docs/RENDIMIENTO.md`, `docs/COMPROMISOS.md`. If the repository has its own docs
structure or a `/staged-build` command that maps these onto it (numbered folders,
task and feature files, line budgets), use that mapping instead.

## Workflow

1. **Read the bases and build the requirements register** — every line classified and
   numbered. → [references/reading-the-bases.md](references/reading-the-bases.md)
2. **Prepare the workspace** — copy the base, rename it, give it its own ports, boot
   it before changing anything. → [references/stages.md](references/stages.md) §1
3. **Write the specification** — personas and journeys by role first (the end-to-end
   tasks people do, across feature areas), then features described in detail, one
   entry per requirement ID, with the domain model and every state machine. This is
   the "describe the features in detail" deliverable and the brief every agent reads.
   → [references/spec-template.md](references/spec-template.md)
4. **Write the plan** — stages, which model does what, what runs in parallel, the rules
   for agents. Show it to the user in a few lines and continue unless they asked to
   approve it. → [references/stages.md](references/stages.md) §3
5. **Build in stages** — foundation (including a pending test per journey), then
   feature waves of vertical slices that turn their journey steps green, a short
   persona round once the first journey passes, then an
   independent compliance audit against the running app, then integration (split
   backend / frontend / manuals). → [references/stages.md](references/stages.md) §4–6b and
   [references/briefs.md](references/briefs.md) for how to brief each kind of agent.
   Integrations the bases name (ClaveÚnica, FirmaGob, mail, storage) each get a faithful
   fake, a live verifier and official-source docs.
   → [references/integrations-chile.md](references/integrations-chile.md)
6. **Verify** — the journey suite completed for every flow and role, a visual check of
   every screen against the pre-persona checklist, then simulated user personas who
   score the app; fix and re-score. The demo data has its own acceptance checks.
   → [references/stages.md](references/stages.md) §7–8 and
   [references/demo-data.md](references/demo-data.md)
7. **Produce the evidence pack** — compliance matrix, demo access, demo video, manuals,
   performance note, and the list of obligations that are not software.
   → [references/evidence.md](references/evidence.md)
8. **Close out** — tell the user where the app is, how to log in, what was verified and
   what is partial.

## Defaults, and why they exist

- **Mandatory first, never overstate.** A feature that is not operative is reported as
  not done. The bases usually say the video must show functionality "efectivamente
  disponible"; an inflated claim is worse than a stated gap.
- **Keep the tender's own words.** The register stores each requirement verbatim next
  to its ID, in the language of the bases, so an evaluator can match the offer line by
  line. The UI, the generated documents and the manuals use that language too.
- **No implicit states.** Every life cycle is an explicit `estado` enum with named,
  guarded, recorded transitions; nothing is deduced from null timestamps, boolean
  combinations, date comparisons at read time or process memory; time-driven
  conditions are applied by jobs; every UI region names its state. Tenders ask for
  "trazabilidad completa" and "control de estados" — implicit states are where both
  break.
- **Every view usable in under 500 ms.** Navigation to usable content, on the
  production build with the target volume loaded, for every view and role. It is a
  gate, not a wish: decide the data-loading pattern in the foundation and measure with
  `scripts/view_timing.py`. → [references/performance-budget.md](references/performance-budget.md)
- **The schema is designed once and reviewed.** Constraints, keys, explicit states,
  append-only history, indexes for every filter, tenancy. Every agent builds on it and
  it outlives the code. → [references/database-design.md](references/database-design.md)
- **Lean UI.** No footnotes, helper paragraphs or filler. Secondary-but-important
  information lives only in an info box shown on hover. Evaluators and daily users both
  read a screen in seconds.
- **Delegate by complexity.** Strongest model for foundations and anything stateful,
  security-sensitive, money-related or cross-cutting; a cheaper model for
  well-specified CRUD, reports, documents, tests and personas. Name the model for every
  subtask in the plan.
- **Vertical slices with disjoint files.** One agent owns one feature area end to end
  (backend, frontend, tests). Contract gaps between a "backend agent" and a "frontend
  agent" are the most common source of bugs in this kind of build.
- **Verify by running.** Agents call their endpoints and open their pages in a browser
  and look at the screenshots; you re-check the riskiest claim of every report.
- **Size the work to the machine.** Check `free -m` and what else is running before
  each wave. A browser session costs about 700 MB; on a laptop run at most two at once
  and three or four agents per wave. An out-of-memory kill can take the user's editor
  with it.
- **Speed targets are acceptance criteria, with evidence.** Local tests under 1 min,
  push to a green smoke test under 3 min (change detection, parallel jobs, template
  database, light seed). Profile before optimizing — in one build 500 of 560 s was the
  session seed, not the tests — and file the before/after numbers.
  → [references/stages.md](references/stages.md) §7
- **Parallel agents follow five rules:** each owns named files; they commit with explicit
  paths only (never `git add -A`, never reset, stash or checkout other agents' work);
  `flock` locks wrap docker and browser jobs; one agent (or you) pushes; and the main
  session relays between agents, who do not talk to each other.
  → [references/stages.md](references/stages.md) Running the process
- **A secret pasted in chat is rotated right away**, before the task continues.
  Credentials live in git-ignored mode-600 files, never in the brief or the spec.
- **Protect shared state and the user's history.** Agents never tear down the stack,
  drop data or touch git history. Do not commit or push unless the user asked.
- **Fictitious data, no impersonation.** Demo data is invented; do not use the buyer's
  logo or emblem. For vulnerable people (children, patients) store codes, never names.
- **The project's own rules win.** If the repository has a CLAUDE.md, rules or its own
  skills (video, UX study, review), follow and use them instead of the defaults here.

## Working with the user during the run

- Give a short status at each stage boundary, and the frontend URL and logins as soon
  as they exist.
- When a new rule arrives mid-run: update the spec and the plan first, then message
  every running agent with exactly what changes for it, then carry it into later briefs.
- Ask only when the answer changes what gets built or touches something that is the
  user's to decide (replacing an existing codebase, real credentials for an
  integration, committing or publishing). Otherwise pick the sensible default, record
  the assumption in the spec, and keep going.

## Bundled scripts

- `python3 -I scripts/pdf_pages.py info <pdf>` — page count and the headings found on
  each page, to locate the technical chapter. `text <pdf> <a>-<b>` prints the text of a
  range; `png <pdf> <a>-<b> <dir>` renders pages when the text layer is missing.
- `python3 scripts/view_timing.py --base <url> --routes-file docs/views.txt --budget 500`
  (plus the login flags) — times every view in one headless browser session and exits 1
  when one is over budget. Needs `selenium`; run it on the production build.
- `python3 scripts/trace_check.py docs/TRAZABILIDAD.md [--spec docs/SPEC.md]` — checks
  that every requirement in the matrix has a screen, a test that exists and a status,
  and that no ID in the spec is missing from the matrix. Run it before close-out.

## Done means

Every mandatory ID demonstrable and traced · desirable features done or honestly
marked · gates green · e2e green with no skips · personas at target with no blocker ·
no implicit state · every view under 500 ms at volume · schema passes the database
checklist · no footnote or filler text · demo starts with one command · demo
access, video and manuals delivered · non-software obligations listed · gaps stated.
