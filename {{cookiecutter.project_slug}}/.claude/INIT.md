# Template initialization checklist

Cookiecutter already set the project name, ports and enabled layers (values in
`.cookiecutter.json`). Run through the rest once, top to bottom.

## 1. Git

```bash
git init -b main && git add -A && git commit -m "Bootstrap from project-template"
git checkout -b develop     # develop is the working default branch
```

## 2. GitHub

```bash
gh repo create <owner>/<name> --private --source=. --push
git push -u origin develop
gh repo edit --default-branch develop
# GCP (per env; details: docs/03-technical/05-deployment/02-terraform.md). First, a
# project owner creates the project, links billing, creates gs://<project>-tf-state and:
#   cd terraform/bootstrap && terraform init -backend-config="bucket=<project>-tf-state"
#   terraform apply -var-file=dev.tfvars      # fill the FILL markers first
# then sets the GitHub secrets from `terraform output` (full list and rationale:
# docs/03-technical/08-security/01-secrets.md):
gh secret set GCP_PROJECT_ID_DEV
gh secret set GCP_WIF_PROVIDER          # workload identity federation, keyless deploys
gh secret set GCP_WIF_SERVICE_ACCOUNT   # the bootstrap deployer
gh secret set E2E_BASE_URL_DEV          # frontend URL, for the smoke test
# Prod (only when a prod project exists; same bootstrap with prod.tfvars):
#   gh secret set GCP_PROJECT_ID_PROD / GCP_WIF_PROVIDER_PROD / GCP_WIF_SERVICE_ACCOUNT_PROD / E2E_BASE_URL_PROD
#   gh variable set PROD_DEPLOY --body true
# Human-supplied secret values go to Secret Manager (01-secrets.md), not to GitHub.
# Protect main: PRs only (from develop), checks must pass, no direct push
gh api -X PUT "repos/{owner}/{repo}/branches/main/protection" --input - <<'EOF'
{
  "required_status_checks": {"strict": true, "contexts": ["checks / lint", "checks / unit", "checks / frontend", "integration / integration"]},
  "enforce_admins": true,
  "required_pull_request_reviews": {"required_approving_review_count": 0},
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
EOF
```

## 3. Verify the skeleton runs

```bash
make verify
```

## 4. Fill the project definition

`docs/01-project-definition/` is the only docs folder that MUST be filled before the
first task: problem, workflows (W-NN), success criteria, KPI definitions (KPI-NN).

## 5. Worker: add it later if needed

Generated without the worker (`use_worker=no`)? `backend/app/worker.py` and migration
`0002_jobs` still ship. To enable it, copy the `worker` service from project-template's
`docker-compose.yml`. When to use: `docs/03-technical/04-architecture-definition/01-cloud-stack.md`.

## 6. First devlog entry

Copy `docs/02-planning/devlog/TEMPLATE.md` → `YYYY-MM-genesis.md`; add it to
`devlog/index.md`.

## 7. Replace the example slice

The `Item` entity (backend + frontend + e2e) is the reference implementation of the
full pattern. Replace it with your first real entity in your first task — do not keep
both. Delete this file when done.
