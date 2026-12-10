# Secrets management

Read this when: adding a secret, or setting up a new repo/environment.

## Rules

- Secrets live in `.env` (local, gitignored) and **GCP Secret Manager** (deployed) —
  never in code, compose files, tfvars, or CI logs. `.env.example` documents the
  names with `# SECRET` and empty values.
- CI reads GitHub Secrets; deploys authenticate keylessly via Workload Identity
  Federation (no service-account key files, ever — don't create `*-sa-key.json`).
- Cloud Run gets secrets as Secret Manager references in the terraform modules, not
  plaintext env.

## Initial GitHub setup (run once per repo)

```bash
gh secret set GCP_PROJECT_ID_DEV
gh secret set GCP_PROJECT_ID_PROD
gh secret set GCP_WIF_PROVIDER           # projects/N/locations/global/workloadIdentityPools/...
gh secret set GCP_WIF_SERVICE_ACCOUNT    # deployer@<project>.iam.gserviceaccount.com
# FILL: one gh secret set per connector secret in .env.example
```

Branch protection commands live in `.claude/INIT.md` step 2 — don't duplicate here.

## Loading a value, and rotating it

- Per-integration real credentials live in git-ignored `.env.<integration>` files, mode
  600, written by a provisioning script that prompts with `read -s` (see
  [../01-project-organization/02-connectors.md](../01-project-organization/02-connectors.md)).
- Terraform creates only the secret container; add the value without tfvars, state or logs:
  `printf '%s' "$VALUE" | gcloud secrets versions add <secret> --data-file=-`.
- Cloud Run reads `latest` when an instance starts: force a new revision
  (`gcloud run services update <svc> --update-labels=rotado=$(date +%s)`); jobs pick it up
  on their next run. Then run the verifier job, revoke the old credential at its source,
  and `gcloud secrets versions disable <n> --secret=<secret>`.
- **A secret pasted in chat (or a log, or a commit) is compromised: rotate it
  immediately**, before continuing the task. Do not reuse, echo or commit it.

## Rotation schedule

<!-- FILL: rotation period per secret and who owns it. -->
