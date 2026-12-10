# E2E validation (Selenium)

Read this when: writing or debugging a UI end-to-end test.

## Run

```bash
make up && make e2e        # parallel (pytest-xdist, one Chrome per worker)
E2E_HEADLESS=0 make e2e    # watch the browser
E2E_BASE_URL=https://<deployed-url> make e2e   # against an environment (CI does this)
```

## Pattern

- Suite lives in `frontend/e2e/`; page objects in `frontend/e2e/pages/` — tests never
  touch selectors directly.
- Tests are `unittest.TestCase` classes; each gets its own driver (xdist-safe).
- Every test screenshots at its end (pass or fail) → `frontend/e2e/screenshots/` —
  these are the artifacts the UI reviewer analyzes (see
  [../../05-guidelines/02-review.md](../../05-guidelines/02-review.md)).
- Keep tests independent (unique data per test) so parallel order never matters.
  Perf-measuring tests run sequentially: `pytest -n 0 -k perf`.

## Adding a flow

1. Add/extend a page object with the new interactions.
2. One test class per workflow (name it after the W-NN id).
3. Assert user-visible outcomes (text on screen), not implementation details.

## One suite, local and cloud modes

Same tests against a deployed environment (`TC_CLOUD=1`, `make e2e-cloud`); no second
suite. Reference: TrazaCard `tests/e2e/helpers/cloud.py`.

- **Browser path only.** The API is internal-only; test setup calls go through the
  frontend's same-origin proxy (`$BASE_URL/api/proxy`), like a user's browser.
- **Cold starts.** Scale-to-zero services wake in tens of seconds: the readiness wait
  hits `/login` with a long timeout, page-load timeout 120 s (60 locally), fewer workers.
- **Unique data per test** (prefixed `E2E-`, unique e-mail per test) so reruns against a
  persistent environment never collide; tests on seeded records find them by state.
- Tests needing a local-only fake carry a `solo_local(reason)` mark and skip in cloud.
- **Mail:** the dev environment redirects all mail to a capture mailbox that the suite
  reads, and real Entra sign-in is its own test
  ([../01-project-organization/04-mail-and-sign-in.md](../01-project-organization/04-mail-and-sign-in.md)).
- A fake the cloud suite needs (a signing simulator for attended OTP) is deployed to dev
  as a service ([../01-project-organization/02-connectors.md](../01-project-organization/02-connectors.md)).
