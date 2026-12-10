# Briefing the agents

An agent starts with nothing but your brief. It has not read the tender, has not seen
this conversation, and cannot ask what you meant. A thin brief makes it solve an
easier problem than the one you have and report success.

## What every brief contains

1. **The goal and why it matters** — what the product is, where this piece fits, who
   depends on its output. One paragraph.
2. **Where it is working** — repository path, what state it is in, what is running and
   on which URLs, the logins.
3. **What to read first** — the spec (name the sections), the plan, the contract
   documents. Point to files; do not paste them.
4. **What it owns** — exact paths. And what it must not touch.
5. **What it can rely on** — contracts, seeded data, shared services, other agents
   working in parallel and what that means (the API may be briefly down; wait, retry,
   do not edit their files).
6. **What done looks like** — the outcome and the verification to perform, concretely:
   which gates, which calls, which pages to open in a browser and look at.
7. **Constraints** — the binding rules (explicit states, UI rules, machine limits, no
   destructive commands, no commits).
8. **What to report** — verified facts with how they were verified, what is partial,
   files touched outside its paths, what the next stage must know. Ask for failures
   stated plainly.

Describe the outcome, not the steps: the agent will read the code and choose a better
route than one you guess in advance. Spend the words on the judgement calls a smart
newcomer would get wrong, not on what it would do anyway.

## Choosing the model

| Work | Model |
|---|---|
| Backend foundation, frontend foundation, integration | strongest |
| Security and identity, money and balances, state machines, multi-step approval flows | strongest |
| Catalog CRUD, parameters, help desk, document repository, reports, dashboards, alerts, manuals | cheaper |
| E2E suites, persona evaluators, demo video | cheaper |
| A fix that crosses modules or changes a state machine | strongest |
| A contained UI or copy fix | cheaper |

## Skeletons

### Foundation (one for backend, one for frontend, launched together)
> You are building the BACKEND|FRONTEND FOUNDATION of <product: one sentence>. Other
> agents will build the feature modules on top of what you deliver, in parallel, so
> the quality of your foundation and of the contract document you write decides
> whether they succeed.
> **Where you are:** <repo, what the base project is, how it was renamed, what is
> running, what the other foundation agent owns>.
> **Read first:** docs/SPEC.md (name sections), docs/PLAN.md, then the existing code.
> **Deliver:** <the list from stages.md §4, adapted to this stack>.
> **Definition of done — verify, don't assume:** <gates; from an empty database twice;
> login as two roles; the kit showcase screenshots at three widths>.
> **Report:** what exists and was verified, what is partial, any deviation from the
> spec and why, what feature agents must know that is not in the contract document.

### Vertical slice
> You are building the feature area "<area>" of <product>: <what a user can do when it
> is finished, and why it matters to the evaluators>.
> **Read first:** SPEC §<sections and requirement IDs>, the journeys that pass through
> this area (§3b, J-NN), PLAN (rules), both contract documents.
> **You own:** <router module, application package, repository files, pages, API
> client file, tests, seed module, and the steps of J-NN that happen in this area>.
> Everything else is someone else's.
> **Rely on:** <shared services, seeded data and logins that let you exercise the
> flow, the neighbours working in parallel>.
> **Done means:** your steps of the journey tests J-NN pass in the browser (a journey
> that continues in an area not built yet stays pending past your last step); every
> requirement ID above works in the running app for the roles
> that should have it and is refused for the ones that should not; states explicit;
> unit tests for the rules; gates green on your paths; your views are under the 500 ms
> budget (`scripts/view_timing.py`, numbers in the report); any table or index you
> added follows the database checklist; you exercised the flow through
> the API and through the UI in a browser — every form submitted on screen, not only
> the pages opened — and looked at the screenshots at desktop and phone width.
> **Report:** per requirement ID — works / partial / not done, and how you verified it.

### Integration
> Every feature area has been built by a separate agent. Make it one product: <full
> demo data through the real use cases, shaped by the video checklist; volume data and
> a measured performance check; production build; gates; cross-module defects; fill
> docs/TRAZABILIDAD.md; one command to start the demo>. You may edit any file. Report
> every requirement ID you could not demonstrate.

### Mid-build persona round
> You are <persona sheet, verbatim>. You have just been given access to <product>.
> Do <journey J-NN, written as the task the persona wants done, not as steps> at
> <URL> with <login>, in a browser, at <the persona's device width>. Keep a screenshot
> of every screen. Score and justify: could you finish, where you hesitated, what you
> did not understand, what looked wrong. You know nothing about how it was built.

### Compliance audit
> Exercise every requirement ID in the running app as the role that should have it
> and one that must not; open every generated file; fill the matrix (route, endpoint,
> test, state). `cumple` only for what you exercised. Findings ranked by whether they
> block admissibility, with how to reproduce. Create your own records with a prefix;
> touch nobody else's. You do not change product code.

### End-to-end tests
> Write browser tests for <flows> as <roles>: page objects, stable test ids, one
> screenshot per step, including what each role must not be able to do. A test that
> fails because the app is wrong is a finding — report it, do not weaken the test.
> Run the whole suite twice when it is written, then only the failing or edited tests
> (`--lf`, test ids) until the final regression run. Tests that act on seeded records
> find them by state in a list, and still pass on a second run.

## When an agent will be resumed
Every long brief should say: work in this order, leave the tree green after each item,
write the contract document early. When a usage limit or a pause has cut agents off,
the resume message states what you observed on disk and on the machine (applied
migrations, what is running, what changed since) and the remaining items in priority
order — the agent's picture of the world is from before the cut.

### Fix
> <Symptom, where, how to reproduce, the evidence (screenshot path, failing test)>.
> Find the root cause — several reports are often one defect. Fix it at the source,
> add a regression test, verify in the browser. Do not special-case the reproduction.

## Reading the reports

A report is a claim, not a fact. Before launching the next stage: run the gates
yourself, open the feature the agent was least specific about, and check that
"verified" names a command or a screenshot. Reports that say "should work" mean it was
not run.
