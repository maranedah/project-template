# CI/CD

Read this when: changing workflows, or a deploy behaved unexpectedly.

## Pipeline

`main.yaml` composes reusable workflows (`workflow_call` + `secrets: inherit`):

```
push feat/** ──────► checks ─► build-images                     (validation only)
push develop ──────► checks ─► build-images ─► deploy dev ─► e2e
PR develop→main ───► checks ─► build-images                     (gate for merge)
push main (merge) ─► checks ─► build-images ─► deploy prod ─► e2e
```

- `concurrency: deploy-<branch>` + cancel-in-progress: superseded runs die early.
- Task completion requires the branch's run green: `gh run watch` (see /finish-task).

## Branch model

`feat/T-NNNN-slug` → PR → `develop` (auto-deploys dev) → PR `develop`→`main`
(protected; checks must pass) → merge auto-deploys prod. Direct pushes to `main` are
blocked by branch protection (`.claude/INIT.md` step 2).

## Fast path (reference: TrazaCard `.github/workflows/`)

Acceptance targets, measured and filed in
[benchmarks/time.md](../../04-findings/benchmarks/time.md): **local `make test` under
1 min; push to a green smoke test under 3 min.** Profile first
([../07-e2e-validation/04-integration-tests.md](../07-e2e-validation/04-integration-tests.md)).

- **`changes` job.** Diffs against the last *green* run of the branch (PR: its base) with
  the compare API, no checkout: a change whose deploy failed stays pending. Outputs per
  area: `backend`, `frontend`, `terraform`, `migrate` (migrations, DB module), `seed`
  (seed code + migrations). Unknown base, >300 files or `workflow_dispatch forzar` → all
  true.
- **Parallel jobs.** lint, unit, frontend, integration (sharded) and image builds start
  together; deploy needs all of them. Images build with `:<sha>` before the checks end, so
  they are not deployable until deploy moves the `:<env>` tag.
- **Deploy only what changed.** Terraform (fmt, validate, saved plan, apply) only when
  `terraform/` changed; services and jobs ignore `image` in terraform and are rolled out
  by digest with `gcloud run services|jobs update`, in parallel; migrations run before the
  API/worker roll out; the seed runs alongside only if its inputs changed.
- **Caches.** Venv (key: hash of `pyproject.toml`), apt, the integration template dump,
  npm + `.next/cache`, Docker layers, terraform providers. Sparse checkout per job.
- **Runners.** Private-repo runners have 2 vCPU: measure xdist `-n`, shard by cost.
- **Postgres tools.** Dump/restore with the `postgres:<major>` image (same doc).
- **S3 stand-in.** CI has no MinIO image to pull: run a `moto_server` from a cached
  virtualenv (`moto[server]==<pin>`) on `:9000` and create the bucket with boto3.

## GitHub and GCP gotchas

- Reusable workflows cannot raise the caller's token: put `permissions: id-token: write`
  (plus `contents: read`, `actions: read` for `changes`) in the **caller** workflow, or
  keyless auth fails inside the callee.
- Branch protection and rulesets on **private repos need GitHub Pro**; without it
  "main is protected" is a convention, so record the decision in the decision log.
- `develop` is the default branch (PRs target it) and deploys dev; `main` is for prod,
  inert until a prod project exists (`vars.PROD_DEPLOY`). Deploy branches keep
  `cancel-in-progress: false`: cancelling an apply half-way locks the state.
- WIF must list each deploying branch
  ([02-terraform.md](02-terraform.md)); a new deploying branch fails auth until added.

## Deploy-time optimization checklist

- Images build with buildx + `cache-from/to: type=gha` — dependency layers hit cache.
- `paths-filter` skips images whose context didn't change (a docs-only push builds
  nothing).
- Keyless GCP auth via Workload Identity Federation — no key files, no key rotation.
- Terraform: `fmt -check` + `validate` gate; plan saved as artifact, applied from it.
- Measure: pipeline duration is a KPI candidate; changes >±20% need a
  [benchmarks/time.md](../../04-findings/benchmarks/time.md) entry.
