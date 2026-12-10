# Terraform

Read this when: changing infra or bootstrapping an environment.

## Layout (two layers)

- `terraform/bootstrap/` — applied **by hand** by a project owner, never by CI: APIs,
  service accounts, Workload Identity Federation (this repo, `develop`/`main` only),
  deployer roles, Secret Manager containers, Artifact Registry, budget{% if cookiecutter.use_storage == "yes" %}, file bucket + HMAC key{% endif %}.
- `terraform/` (root) — applied **by CI** with a deployer that manages no project IAM:
  `network/` (VPC, Direct VPC egress subnet, Cloud NAT), `database/` (Postgres VM),
  `backend/` (Cloud Run service{% if cookiecutter.use_worker == "yes" %}, worker pool{% endif %}, jobs `migrate` / `seed` /
  `verify-integrations`, Cloud Scheduler), `frontend/`. Per-env settings: `env/<env>.tfvars`.
- Root references bootstrap things by deterministic names (`<prefix>-<secret>`, `<prefix>-<sa>`).
  Cloud stack rationale: [../04-architecture-definition/01-cloud-stack.md](../04-architecture-definition/01-cloud-stack.md).

## First deploy of a project (per env)

1. Create the GCP project, link billing, create `gs://<project>-tf-state` (versioned).
2. Fill `bootstrap/<env>.tfvars`; `cd terraform/bootstrap && terraform init
   -backend-config="bucket=<project>-tf-state" && terraform apply -var-file=<env>.tfvars`.
3. Set GitHub secrets from its outputs ([`.claude/INIT.md`](../../../.claude/INIT.md) step 2).
4. Add the human-supplied secret values ([../08-security/01-secrets.md](../08-security/01-secrets.md)),
   fill `env/<env>.tfvars` (`FILL` markers) and push to `develop`: the first run applies
   the root with `terraform` forced, then run the deploy with dispatch `seed`.
5. The root's first apply needs the three images to exist: CI builds and pins them first.

## Commands

```bash
make tf-check                      # fmt + validate, root and bootstrap, no credentials
cd terraform && terraform init -backend-config="bucket=<project>-tf-state"
terraform plan -var-file=env/dev.tfvars -var project_id=<id> -var env=dev \
  -var backend_image=... -var migrate_image=... -var frontend_image=...
```

## GCP gotchas

- **Cloud Scheduler is not offered in `southamerica-west1`**: `scheduler_region` defaults
  to `southamerica-east1`; it only stores the calendar and calls the backend over HTTPS.
- **Org policy rejects `allUsers`** (`iam.allowedPolicyMemberDomains`): the public
  frontend uses `invoker_iam_disabled = true` instead of an invoker binding. The backend
  is `INGRESS_TRAFFIC_INTERNAL_ONLY` + the same flag (Cloud Scheduler and the VPC still
  reach it; the app checks `APP_TASKS_TOKEN`).
- **Secrets are read as `latest` when an instance starts** (and by the DB VM at boot):
  rotating one needs a new revision / VM restart ([../08-security/01-secrets.md](../08-security/01-secrets.md)).
- **Terraform ignores the image once created** (`ignore_changes`): CI rolls out by
  digest; terraform must not revert it. It still needs the vars to plan: CI pins them.
- **Disposable DB VM** (COS, no public IP, data on the boot disk): recreating it empties
  the DB; run the deploy with `seed`. `lifecycle` ignores the moving `cos-stable` image.
- **Moving the `:<env>` tag needs `artifactregistry.tags.delete`**: the deployer has
  `repoAdmin` on that repository only. The registry's cleanup keeps `:<env>`, `:buildcache`.
- **WIF `attribute_condition`** names the repository, its numeric id and every deploying
  branch (`deploy_branches`); a branch not listed gets an opaque auth error.
- The tasks token is generated in bootstrap and read by the root for Cloud Scheduler, so
  it sits in the root state: keep the state bucket private.
