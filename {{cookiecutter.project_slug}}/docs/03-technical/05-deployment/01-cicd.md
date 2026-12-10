# CI/CD

Read this when: changing workflows, or a deploy behaved unexpectedly.

## Pipeline

`.github/workflows/main.yaml` composes reusable workflows (`workflow_call` +
`secrets: inherit`); project constants (prefix, region, worker) come from the rendered
`.github/project.env`, which every job loads into the environment.

```
PR → develop | main ► changes, checks ‖ integration ‖ build-images (no push)
push develop ───────► … build-images (push) ─► deploy dev ─► smoke      (e2e-cloud afterwards)
push main ──────────► … deploy prod ─► smoke, only if vars.PROD_DEPLOY=true + prod secrets
```

- Branch model: `feat/*` → PR → `develop` (auto-deploys dev) → PR `develop`→`main`
  (prod, inert until a prod project exists). Branch protection:
  [`.claude/INIT.md`](../../../.claude/INIT.md) step 2.
- Task completion = the branch's run green: `gh run watch` (see /finish-task).
- Targets: **local `make test` under 1 min; push to green smoke under 3 min.** Profile
  first ([../07-e2e-validation/04-integration-tests.md](../07-e2e-validation/04-integration-tests.md));
  file measurements in [benchmarks/time.md](../../04-findings/benchmarks/time.md).

## Fast path (reference: TrazaCard `.github/workflows/`)

- **`changes`** diffs against the last *green* run of the branch (PR: its base) with the
  compare API, no checkout, so a change whose deploy failed stays pending. Outputs:
  `backend`, `migrate`, `frontend` (image inputs), `terraform`, `run-migrations`, `seed`.
  Unknown base, >300 files or dispatch `force` → all true.
- **Parallel.** lint, unit, frontend, integration and image builds start together; deploy
  needs all. Images are tagged `:<sha>` before the checks end, so they are not deployable
  until deploy moves the `:<env>` tag.
- **Frontend image.** Built on the runner (`vite build`; `node_modules` restored by
  `actions/cache` keyed by the lockfile) and packed by `frontend/Dockerfile.ci` with a
  plain `docker build`/`push`: BuildKit's GHA cache reported CACHED but returned no
  blobs, so `npm` re-ran (146 s). Typecheck lives in the parallel `frontend` check and is
  skipped in the image build; local `Dockerfile` keeps both gates. Forced full run went
  6m47s → 3m00s, a frontend change 3m31s → 2m24s.
- **Other images** use buildx with the registry cache in Artifact Registry (`:buildcache`,
  `mode=max`, OCI) on develop/main. PRs keep the GHA cache: WIF rejects PR refs.
- **Deploy only what changed.** Terraform (fmt, validate, saved plan, apply) only when
  `terraform/` changed. Otherwise images roll by digest in parallel with
  `gcloud run services|jobs update` (worker: `gcloud beta run worker-pools update`);
  Terraform ignores `image` after creation. Order: jobs get the image → migrations →
  backend/worker/frontend, seed and `:<env>` tags in parallel (seed only if its inputs
  changed or dispatch `seed`). Dispatch `verify` runs the `verify-integrations` job.
- **Caches.** venv at `backend/.venv` (key: pins + `pyproject.toml`; touched after a
  restore so `make` does not rebuild it), apt, integration template dump, npm, Docker
  layers, terraform providers. Sparse checkout per job.
- **Runners** have 2 vCPU: measure xdist `-n`, shard by cost. Dump/restore with the
  `postgres:<major>` image ([03-backup-restore.md](03-backup-restore.md)).
- **S3 stand-in.** No MinIO image to pull in CI: run `moto_server` from a cached venv
  (`moto[server]==<pin>`) on `:9000` and create the bucket with boto3.

## Post-deploy tests

- **Smoke** (`e2e.yml`, blocks): `make smoke BASE_URL=<frontend url>` — the SPA is served
  and `/api` answers through the frontend → backend path. Needs secret `E2E_BASE_URL_DEV|PROD`.
- **Full suite** (`e2e-cloud.yml`, non-blocking): `workflow_run` after a green develop run;
  own concurrency group, so a newer push cancels the one in flight (**freeze pushes to
  get a full timing**); 2 pytest workers on the 2-vCPU runner.

## GitHub and GCP gotchas

- Reusable workflows cannot raise the caller's token: `permissions: id-token: write`
  (plus `contents: read`, `actions: read`) live in the **caller**, or keyless auth fails.
- Branch protection on **private repos needs GitHub Pro**; without it "main is
  protected" is a convention: record the decision.
- Deploy branches keep `cancel-in-progress: false`: cancelling an apply locks the state.
- WIF must list each deploying branch ([02-terraform.md](02-terraform.md)); PR runs
  cannot authenticate, so they never push or deploy.
