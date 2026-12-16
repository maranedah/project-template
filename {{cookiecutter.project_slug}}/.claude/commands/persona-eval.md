# /persona-eval — simulated users use the app, score it (SUS and an optional feature rubric), and the app is improved

Arguments (`$ARGUMENTS`, optional): `n=<personas>` (default 10), `target=<score>`,
`rounds=<max>` (default 3), `scope=<route or module>`, `eval-only`, `journey=W-NN`
(mid-build round: only the personas whose work is that journey, once it first passes),
`rubric=<file>` (a `study.json` with `rubric`/`checks`/`login_by_agent`; default
`tools/ux_study/study.json`). `target=<score>` is the SUS, or the rubric mean when a rubric is set.

Run the `ux-study` skill (`.claude/skills/ux-study/SKILL.md`) — it owns the method, the
session harness, the memory guard (two browser sessions at most), "Feature rubric and
target", "Signed-in personas" and the honesty caveats. This command only sets how to use it for a product build:

1. **Panel by role.** Besides the skill's spread (beginner, expert, low vision,
   low confidence, outsider), cover every role of the product with its own seeded
   login, at least two phone-sized windows, and one sceptical evaluator who checks the
   requirement list. Tasks are each role's real jobs, with realistic data. If the
   project already defines personas and journeys (docs/01-project-definition/02-workflows.md),
   use them: each persona's tasks are its journeys, worded as what it wants done.
2. **Rules the personas judge by.** No footnotes or filler text; secondary information
   only in hover info boxes; every state explicit (no blank areas, disabled actions say
   why). Violations are findings.
3. **Before a round.** Rebuild the demo data and serve the production build; check
   each persona's hand-offs are seeded at its side (a receiver needs something already
   sent) and look at every blocker yourself before fixing — in the first real round
   most blockers were demo data. Personas prefix what they create (`Ronda<N>`) and use
   dedicated accounts for lock-out, password reset and MFA. 200 % zoom is a 720×450
   CSS viewport at device scale 2 via the DevTools protocol. Personas whose tasks touch
   a feature in progress wait for it. Check each URL serves the production build, not
   the dev server. A persona caps its score on one visible defect: fix home figures,
   exports and main actions first, and look at one real export after any renderer
   change. Plan a verification pass after the last round for personas that dropped.
4. **Improve between rounds** unless `eval-only`: fix by number of sessions hit and
   severity; root causes, not the persona's exact path; regression test per fix;
   `make test` + `make e2e` green before the next round. Fix agents may code and run
   gates while a batch runs but never restart services; deploy once between batches.
5. **Stop** per the skill: target met (with a rubric: mean and no item below `min_item`,
   plus every check in its bar), two rounds gaining < 0.3 on the 1-7 mean
   (`rubric_trend.flat_stop`), or `rounds` reached. Without a rubric use the SUS rule.
6. **Report** the per-persona table per round (SUS, rubric mean, checks ok/checked), what moved it, the remaining issues,
   and the skill's caveat that these are role-plays, not users.
7. **Harness.** Personas drive the app through `tools/personas/` (one shared headless
   Chrome, one context per persona, one action per Bash call), not through the skill's
   own session CLI, when this command runs the panel. Setup, CLI, capacity (10 at once,
   8 while e2e runs, keep 2 GB free) and the load wave:
   docs/03-technical/07-e2e-validation/03-persona-harness.md.
