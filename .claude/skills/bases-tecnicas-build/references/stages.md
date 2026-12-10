# The staged process

The same process works for any requirements source, not only tenders.

Contents: 0 Intake · 1 Workspace · 2 Specification · 3 Plan · 4 Foundation ·
5 Feature waves · 5b Compliance audit · 6 Integration · 6b Manuals · 7 End-to-end and visual check · 8 Personas ·
9 Demo evidence · 10 Close-out · Running the process

## 0 · Intake
Read the source, build the requirements register, record assumptions.
See [reading-the-bases.md](reading-the-bases.md).

## 1 · Workspace
- New project: copy the base without VCS history, dependencies, build output or
  caches; rename the product identifiers (package, env prefix, database, cookie —
  two apps on `localhost` share cookies by name); give it its own compose project name
  and host ports so it runs next to the original. Pin the compose network to a subnet
  that no local network uses (for example `10.213.77.0/24`): on a machine with many
  compose projects Docker falls back to `192.168.x.0/20` ranges, and one that overlaps
  the home or office LAN makes every published port hang from the host while the
  containers still see each other. If the base is a template with an
  init checklist, follow the checklist instead.
- Look at the target directory before writing into it. If it already holds a project,
  merging is the user's decision.
- Start a local git repository and stage the starting point as a baseline for diffs.
  Do not commit unless the user asked.
- Backend services run from the built image, with no source mount and no reload
  watcher; only the tools container (migrations, seed, lint, tests) mounts the code. A
  mounted source looks convenient, but with several agents saving files every restart —
  yours or another agent's — boots the API on someone's half-written code. Order the
  Dockerfile so dependencies install before the code is copied; a code change then
  rebuilds in seconds. The frontend dev server may hot-reload while building;
  measurements, e2e, personas and the demo run against a production build.
- The restart target rebuilds and recreates the containers
  (`up -d --build --no-deps --force-recreate`), not `docker compose restart`: a plain
  restart keeps the old image, so a rebuilt image silently never runs.
- Boot the stack and confirm it responds **before** changing anything, so later
  failures are yours and not inherited.
- Check the machine (`free -m`, `nproc`, what else is running) and size the
  parallelism to it.

## 2 · Specification — `docs/SPEC.md`
See [spec-template.md](spec-template.md). Personas and journeys by role come first,
then the features in detail, each citing its journeys; the spec is also the first
thing every agent reads.

## 3 · Plan — `docs/PLAN.md`
- A stage table: work · model · runs in parallel with / after.
- The local-stack cheat sheet: URLs, how to run checks, migrations, seed, restart.
- The rules every agent follows: read the spec first; stay inside owned paths; never
  destroy shared state; how to make a schema change; explicit states; UI rules; machine
  limits; verify before reporting; the report format.
- Coverage check, before anyone builds: every requirement ID has an owner stage and a
  verification method (journey test, unit test, document, measurement, service
  commitment), and every journey has an owner for each of its steps. An ID with no
  owner is a gap now; an ID whose verification is scheduled later is not a finding
  when an audit runs earlier.
Show the plan to the user in a few lines and proceed.

## 4 · Foundation (strongest model; backend and frontend in parallel)
Everything built later inherits the quality of this stage, so it gets the best model
and your closest review.
- **Backend:** remove what does not belong; one baseline schema covering the whole
  domain model, designed and self-reviewed against [database-design.md](database-design.md); entities, state machines and rules with unit tests; ports and
  repositories split one file per module so agents do not collide; shared services
  designed once (audit, documents, notifications, PDF/Excel, business calendar,
  parameters, data scope, pagination, errors); a registered stub for every feature
  area; an idempotent, modular seed; `docs/CONTRACT_BACKEND.md` with signatures,
  recipes and the file-ownership map per feature area.
- **Journey skeleton:** the e2e project (driver, page-object base, screenshot per step,
  report) and one test per journey from SPEC §3b, its steps written as page-object
  calls and marked pending. Pending tests run and report as pending, not as passing.
- **Frontend:** remove what does not belong; brand and tokens; app shell and
  permission-filtered navigation; the complete UI kit, including the hover info box,
  the central state map and explicit-state wrappers; the data-loading pattern that
  meets the 500 ms view budget and the `data-view-ready` marker
  ([performance-budget.md](performance-budget.md)); API client core with one file per
  feature area; a guarded placeholder page for every route; a public showcase page of
  the kit; `docs/CONTRACT_FRONTEND.md` with recipes, component props and the ownership
  map.
- **Gate:** lint, types and unit tests green; schema and seed from an empty database,
  twice; the database checklist passes; login works; the shell renders for two
  different roles; the placeholder views are under the 500 ms budget.
Before fanning out, read both contract documents, run the gates yourself and look at
the screenshots.

## 5 · Feature waves
Wave 1: areas that depend only on the foundation. Wave 2: areas that need wave 1's
data (balances, reports, alerts). Each agent owns one area end to end. How to
write the briefs: [briefs.md](briefs.md).

Each area agent also owns the journey steps that land in its area: it implements them
in the journey tests and makes them pass in the browser before reporting. A journey
whose steps span two areas turns green only when both are done — which is the point:
the seam is tested by the second agent, against the first agent's real screens.

**Mid-build persona round.** As soon as the first complete journey passes, run a short
persona round (three or four personas whose work is that journey; see §8) on it. The
kit's patterns — tables, filters, forms, dates, messages — are by then copied into
every new screen; a defect found here is fixed once in the kit instead of forty times
at the end.

Area agents verify through the API far more readily than through the screen, and
"opened the page and it rendered" is not "submitted the form". Ask for the forms to be
driven in the browser, and expect that most were not until someone else does it.

## 5b · Compliance audit (cheaper model, one agent, read-only)
As soon as the last wave lands, give one fresh agent the requirement register, the
running app and every login, and nothing else to do: exercise each requirement as the
right role (and as a role that must be refused), open every generated file, and fill
the traceability matrix with route, endpoint, test and a state. Its findings, ranked
"blocks admissibility / met in part / minor", are the integration agenda. Builders
grade their own work generously; this audit is where missing manuals, a missing e2e
suite, an unmeasured load requirement and cross-module rule conflicts show up while
there is still time. Run a short version again at close-out.

## 6 · Integration (strongest model; split it)
Full demo dataset created through the real use cases, shaped by the video checklist;
volume dataset and a measured performance check at the stated volumes plus headroom
— endpoints and every view under the 500 ms budget, as two roles;
production build; all gates green; cross-module gaps fixed; traceability matrix
filled; one command that brings up the demo on a clean machine.

This is too much for one agent and one context. Split it: **backend** (schema, rules,
seed, volume, load, deployment), **frontend** (kit polish, lists that fit, production
build, view timing) and, once the screens are stable, **manuals**. Give the backend
agent a strict order and a point to stop and report — "clean dataset and one-command
rebuild proven, then report" — because the e2e suite, the manuals and the video all wait
on that dataset and should not wait on the load test.

The seed's own acceptance checks — rules it must obey, hand-offs seeded at both sides,
dedicated accounts, public reference data — are in
[demo-data.md](demo-data.md). What the demo dataset needs, learned the hard way:
- Every state of every life cycle present at least once, checked by a script that
  counts them; states that last seconds (a job running) are listed as exceptions with
  the reason.
- Dates relative to the day the seed runs, so "expires in two weeks" and "deadline
  tomorrow" still hold when the demo is given a week later, and the time-driven jobs
  run once at the end of the seed.
- Each demo login finds work waiting that fits its role, and `docs/DEMO.md` lists those
  records by folio so the e2e suite, the manuals and the video can rely on them.
- Built from an empty database twice with identical counts, on a scratch database —
  never by resetting the shared one while agents use it. The coordinator runs the clean
  rebuild of the shared database once the others are idle, and the reset target refuses
  to touch it without an explicit confirmation flag.
- Agents prefix the records they create in shared data (`AUD-`, `E2E-`, `MAN-`); the
  clean rebuild removes them all, so nobody spends time deleting test leftovers.

## 6b · Manuals (cheaper model, after integration)
The manuals are generated from the journeys, not written from scratch: each journey
becomes a task in the user or administrator manual, with the final labels, the
screenshots and the messages filled in. One Markdown source rendered both in the app
and as PDF, screenshots produced by a script that reaches records through their lists.
The writer still carries out every procedure in the browser as the right role before
publishing it; a step that cannot be completed is a test result — route it to the fix
round.

## 7 · End-to-end tests and visual check
The journey tests written since the foundation are the core of the suite; this stage
completes them (every role, what each role must not be able to do, phone width) so no
test is left pending. Browser tests use page objects, stable test ids and a screenshot
per step. Then look at every
screen yourself at desktop and phone width. Defects go back to an agent; repeat until
the suite is green with no skips.

Run the whole suite only when the whole suite is in question: twice when it is first
written (the second run proves it repeats and does not depend on data the first run
used up), and once as the final regression check after a round of fixes, because a fix
can break a test that passed. Every other run — confirming a failure, checking a fix,
re-checking a test you edited — runs only those tests (`pytest --lf`, or the test ids).
A full browser run holds the machine's only browser slot for tens of minutes and blocks
every other agent that needs it; put this rule in the e2e brief.

**Speed targets** (acceptance criteria; measure them and file the numbers): the unit
suite under 1 minute locally, and a push to a green smoke test under 3 minutes.
- Profile before optimizing: time fixtures and the seed (`--durations`). In one build 500
  of 560 s was the session seed fixture.
- Integration tests on a template database: seed once, keyed by a hash of migrations,
  source, pins, seed settings and the date; clone per xdist worker with
  `CREATE DATABASE … TEMPLATE`; build into a temp DB and rename on success; in CI cache a
  `pg_dump` under the same key, taken with the `postgres:<major>` image's tools (the
  runner's are newer and mismatch). A seed-size setting and a seed-only light PDF
  renderer shrink the template's seed (463 s to 27 s); the demo keeps full volume.
- Seeds that rerun must not collide: deterministic ids only on the first, empty run.
- CI: a change-detection job against the last green run, terraform only when `terraform/`
  changed, migrate/seed only when their inputs changed, images built in parallel with the
  checks. Private-repo runners have 2 vCPU: measure the xdist `-n` (`-n 4` was best
  locally, `-n auto` worse).
- One e2e suite with a local and a cloud mode (cloud: through the frontend proxy only,
  long cold-start waits, unique test data).

Before the personas, check the app against the defects that every persona round has
found so far. Each one costs a persona round when it is left for the personas to find:

- **Figures.** One definition per total and per count, in the domain, used by every
  screen, report and export (see database-design.md, Money identities). A home tile
  leads to a list filtered so its count equals the tile, counting the same thing
  (cards, not assignments). A list shows the date that matters to the role reading it
  (the reporting deadline, not the card's expiry). The link carries the whole filter in
  its URL, and an integration test logs in as each demo role and asserts every tile,
  money figure and chart bar equals the list it opens; in the gift-card build this
  mismatch alone held five personas below 8 until the test existed. A chart whose ⓘ
  names a report links to it; a figure that two screens show with different scopes
  gets two names ("deadlines overdue" vs "cards expired"), never one word for both.
  Where figures should add up (usable + to refund + other = total, a row's states =
  its total), show the missing term and test the identity.
- **Reasons.** A disabled action says why and what to do next, visible without hover
  on touch screens, and the next action itself is on the screen as the primary button
  (a disabled «Approve» that says "send it back first" sits next to «Send back»). The
  API supplies both the reason and the suggested action. A rejection or observation shows its reason, author and date at
  the top of the record and beside the item, not only in the history. A record waiting
  on another unit shows a status from the receiver's side ("waiting for the national
  office to send it"), supplied by the API.
- **Guards.** A parent transition checks its children (approve only when every item is
  resolved), in the domain, and the allowed-actions reason says it. A configuration
  object with a life cycle (approval flows, rules) has a draft state; saving does not
  make it live.
- **Kit.** Labels wrap instead of ending in "…"; amounts never overflow; 44 px targets
  on coarse pointers; focus moves into menus, drawers and dialogs and back out, and to
  the page heading after navigation; every row control has a unique accessible name;
  hint text contrast ≥ 4.5:1. A validation error moves focus to its field; fields that
  appear or become enabled are announced (polite live region); pages with a results
  table offer a skip link to it. Person pickers always show a disambiguator (email).
  On a phone, a list row is a compact card (folio, status, one or two key figures) and
  the step's main action stays in view (sticky bar).
- **Consequences.** An action that notifies people, creates a large artifact or
  changes data in bulk confirms first, stating scope and how many (people notified,
  rows created, size); new rules and recipient lists start empty, not pre-filled.
  Reading never writes: a download serves what exists and creates nothing.
- **Audit.** Failed sign-ins and wrong second-factor codes are audited; "sensitive
  events" is an explicit allow-list in the domain, not "everything except logins";
  a no-op transition (X → X) is never recorded.
- **Files.** Generated PDFs never cut identifiers or money: columns sized to content,
  landscape for wide tables, header repeated per page. An export shows its state
  (preparing, ready, error with retry) and its file name is unique to the second. All
  times shown or written in the local time zone through one helper.
- **Access.** Emails link to the configured public URL. A temporary password forces
  the password change on the server before any other page. The read-only roles that
  evaluators and auditors use can open every screen the compliance matrix cites, and
  the matrix routes are real routes (detail pages accept the human folio).

## 8 · Personas
Use the project's UX-study skill or `/persona-eval` command if it has one. Otherwise:
use the persona sheets from SPEC §3.x (about ten, covering every role, both ends of the
digital-skill range, phone users, one accessibility need, one sceptical evaluator);
give each to a fresh subagent that knows only its persona sheet, its journeys, the URL
and its login; it does its real tasks in the running app in a browser, keeps screenshots, and scores with evidence
(completion, clarity, steps, trust, feedback, visual quality, device fit,
accessibility). Consolidate, fix the issues by impact, and re-score with fresh
evaluators that do not see earlier scores. Stop when every persona meets the target
with no blocker, or after three rounds. Say in the report that these are simulated
users: good at finding defects, not a prediction of adoption.

Running a round:
- Personas use the production build on the demo data, freshly rebuilt, and run in one
  wave: one shared headless Chrome with an isolated browser context per persona, driven
  by a small CLI harness (Playwright, system Chrome). Measured on 16 GB / 16 cores:
  ~0.35-0.4 GB per active context, 10 contexts 3.2 GB mean, navigation p95 437 ms, so
  10 at once (8 while e2e runs); quota, not RAM, is the limit. Each persona works on
  its own records; personas that change shared settings get their own user or run last.
- The e2e suite runs with `pytest-xdist` (6 workers, `--dist loadfile`, one Chrome per
  worker reused between tests) and tests touching global state marked `serial` and run
  after. Measured: 128 tests in ~2:20 instead of ~25 min. Several API workers need no
  state in process memory; the scheduler stays in a single worker process.
- Personas whose journeys touch a feature still being built wait for it to land; run
  the others first.
- Write one common brief (rules, how to drive the browser, what to report) and a short
  per-persona brief (sheet line range, goals as the persona would say them, login,
  device). Destructive access journeys use the dedicated accounts from demo-data.md.
- Emulate 200 % zoom with a 720×450 CSS viewport at device scale 2 through the
  DevTools protocol; `--force-device-scale-factor` alone leaves the viewport at full
  width.
- Before fixing, look at each blocker yourself: in the first gift-card round most
  blockers were demo data (missing receipts, a shipment never sent), not code.
- Fix agents may code and run the unit and integration gates while personas run, but
  must not restart services; deploy once between batches (migrate, rebuild the data,
  rebuild the images) so a persona never evaluates a half-deployed app.
- Point personas at the production build only. A TLS front or alias that still proxies
  to the development server shows other agents' unfinished code; check what each URL
  serves (hashed chunk names) before a round, and keep the brief's URL in step.
- After any change to a renderer (PDF, Excel, charts), render one real export and look
  at it before the next round. In the gift-card build, adding a chart to report PDFs
  leaked its fill colour into every table row; unit tests passed and three personas
  capped their scores on it. Test the drawing state (parse the PDF content stream for
  table fills), not only the values.
- Fixing evaluator findings can regress others' scores: in round 3 the average still
  rose (6.5 → 7.3 → 7.8) but two personas dropped on one regression. Re-run the full
  e2e suite and a visual pass over exports after each fix batch.
- Data read from images (OCR) needs a confidence per field: prefill only confident
  fields and ask for the rest. A wrong amount offered with full confidence costs more
  trust than a blank field.
- Personas cap their whole score on one visible defect (an unreadable export, a number
  that does not match its list), so fix what every role sees first: exports, home
  figures, the main action of each screen.
- Fix agents work by ownership area (for example: home figures and their definitions;
  seed and audit; documents, matrix and exporter), each told which files the others
  own. Route every finding to the owner, keep one queue file per round, and resume the
  same agent with the next batch instead of starting a new one: it keeps the context
  and costs less.
- Budget the rounds so the last one is followed by a short verification pass: the
  fixes after the final round are otherwise never seen by an evaluator. At minimum
  re-run the personas whose score dropped on a regression.

## 9 · Demo evidence
See [evidence.md](evidence.md).

## 10 · Close-out
Tell the user: the URL and the logins; what was built and how it was verified (gates,
e2e count, persona scores per round); what is partial or assumed, plainly; where the
evidence is. Save to project memory only what a future session would otherwise have to
rediscover (ports, logins, how to run the suite).

## Running the process

- **Stage boundary routine:** read each agent's report sceptically, re-run the gates
  yourself, spot-check the riskiest claim in the running app, stage a baseline, launch
  the next stage, give the user a short status.
- **A new rule arrives mid-run:** spec and plan first, then every running agent, then
  later briefs.
- **An agent comes back partial or wrong:** send it a follow-up naming the specific
  gap; if it fails again, hand the piece to the stronger model. Never mark it done.
- **Agents share one small machine:** give them machine-wide locks instead of asking
  for restraint — `flock -w 1800 /tmp/<project>-docker.lock <tool job>` for lint, types,
  tests and migrations, and `flock -w 1800 /tmp/<project>-browser.lock <browser script>`
  for headless browsers — and write the commands into the plan so every brief inherits
  them. A restart builds an image from the shared working tree, so one agent's restart
  can still ship another agent's half-written file: have them run the gates before
  restarting, and deploy fix rounds once, from the coordinator.
- **Parallel agents on one working tree:** the plan assigns every file or directory to
  one agent, and each brief lists what it owns and must not touch. Agents commit only if
  asked, and then with explicit paths (`git commit -- path…`; never `git add -A` or `-a`),
  and never revert, reformat, stash, checkout or reset files they do not own: the tree
  holds other agents' unfinished work and the user's. Exactly one agent, or you, pushes.
  Agents do not message each other: you relay what one needs to know to the other, with
  the observed state.
- **An agent is cut off (usage limit, crash):** its work is on disk and its context is
  kept. When requests are accepted again, send it a message with the state you
  observed and the remaining priorities instead of starting a new agent. Ask long
  agents to write their contract document early and to keep the tree coherent at
  every step, so a cut-off costs minutes, not the stage. A usage limit is on the
  account, not on a model: every agent stops in the same minute, and nothing restarts
  by itself. Tell the user when the limit resets and that a message from them is what
  resumes the work. In briefs written after the first cut-off, put the work in strict
  priority order and ask the agent to stop and report after the part other stages are
  waiting for.
- **The 5-hour quota reaches 95 %: stop before the limit cuts you off.** Check the
  quota at every check-in. The status line receives
  `rate_limits.five_hour.used_percentage` and `resets_at`; have it write them to a file
  the session can read (`~/.claude/state/rate-limits.json`), and add a `PreToolUse`
  hook on the agent tool that refuses new agents at 95 % or more. At 95 %:
  1. Send every running agent "checkpoint and stop": finish the current edit, leave
     the tree passing its gates or note what is red, report state and next step.
     Stop the ones that do not answer within a few minutes; stop browser and docker
     jobs too.
  2. Write `docs/REANUDAR.md`: each agent's id, what it finished, what remains, and
     the order to resume in.
  3. Schedule a one-off check-in a few minutes after `resets_at` (a scheduled
     trigger or a wake-up), whose prompt is "resume from docs/REANUDAR.md", and tell
     the user the reset time.
  4. After the reset, check the machine (next item), then resume each agent with
     SendMessage and its line from `REANUDAR.md`; never start a new agent for the
     same work.
  Stopping at 95 % costs a few minutes; being cut off mid-edit by the limit leaves
  half-written migrations and red gates, and nothing restarts by itself.
- **Coming back after a pause:** look at the machine before resuming anyone — is the
  stack answering from the host, which migration is applied versus on disk, which
  processes did cut-off agents leave behind (a wait loop written as
  `while pgrep -f script.py` matches its own command line and never ends). Then tell
  each resumed agent what you observed; its picture of the world is from before.
- **After each foundation or wave, use the app yourself in a browser with a real
  login**, as two roles, before believing the reports: open a menu, log out, visit a
  forbidden route. The defects that block every later agent (a popover that never
  positions, a login that needs a field nobody documented) show up in the first minute
  and in no unit test.
- **Labels for states have one source.** Generate the frontend state map from the
  backend enums (labels and tones served by an endpoint, a sync script with a check
  mode) so two agents can never show the same state under two names.
- **Do not stop between stages** unless a decision is genuinely the user's.
