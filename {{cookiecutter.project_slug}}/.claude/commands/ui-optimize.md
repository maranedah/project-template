# /ui-optimize — UI/UX audit & optimization

Audit the frontend, report issues, then apply the high-confidence fixes.
Scope: the files or route in `$ARGUMENTS`; else the changed `.tsx` files in the diff;
else all of `frontend/src/`.

## Ground rules
- Atomic placement and API access per `.claude/rules/frontend.md`; reuse an existing
  atom/molecule before writing markup.
- Design tokens only (the project's theme variables); flag hardcoded colours and
  one-off spacing.
- Budgets: docs/03-technical/06-constraints/01-budgets.md.
- **View budget**: every view usable in under 500 ms on the production build at
  volume; measure with the `view_timing.py` script of the `bases-tecnicas-build` skill.
- **Lean UI**: no footnotes, helper paragraphs, captions or filler. Information that is
  important but secondary lives only in an info box shown on hover/focus/tap.
- **Explicit states**: every data region renders a named state (loading, empty, no
  results, error with retry, no permission, offline); forms show unchanged / dirty /
  saving / saved / error; a disabled action says why. Status shown is the status the
  API returns, never derived in the component.

## Dimensions (score 1–5 each, with `file:line` evidence)
Clarity · simplicity · speed (perceived and real) · organization · consistency ·
feedback and states · accessibility · responsiveness · resilience (long text, missing
data, large numbers, error responses).

## Output
1. Scorecard, one line per dimension.
2. Findings by impact: `file:line — problem — concrete fix`, tagged
   `[blocker] / [should] / [nice]`.
3. Quick wins.

## Then optimize
Apply the unambiguous `[blocker]` and `[should]` fixes; leave large or subjective
redesigns as proposals. Do not change behaviour or the meaning of copy without
flagging it. Finish with `make lint` and `npm run typecheck`, and look at the screens
you changed (docs/03-technical/07-e2e-validation/02-screen-capture.md).
