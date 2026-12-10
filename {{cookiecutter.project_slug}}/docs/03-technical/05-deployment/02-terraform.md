# Terraform

Read this when: changing infra or bootstrapping an environment.

## Layout

`terraform/` root (provider, module calls, budget stub) + `backend/`, `frontend/`
modules (Cloud Run v2 service stubs — uncomment and fill on first deploy).

## State & environments

- Remote state in GCS, one bucket per env, injected at init:
  `terraform init -backend-config="bucket=<project>-tf-state-<env>"`.
- Two GCP projects (dev/prod); env selected by branch in CI (`deploy.yml`), by
  `-var env=` locally.

## Commands

```bash
cd terraform
terraform fmt -check && terraform validate
terraform plan -var project_id=<id> -var env=dev -out=tfplan
terraform apply tfplan          # CI applies the saved plan artifact
```

## GCP gotchas

- **Cloud Scheduler is not offered in `southamerica-west1`.** Give it its own region
  variable (TrazaCard: `southamerica-east1`); it only stores the calendar.
- **Moving the `:<env>` image tag needs `artifactregistry.tags.delete`**, which the writer
  role lacks: grant the deployer `roles/artifactregistry.repoAdmin` on that repository
  only (not the project).
- **WIF `attribute_condition` must name every deploying branch**
  (`assertion.ref in ['refs/heads/develop', 'refs/heads/main']`) plus repository and
  repository id; a branch not listed gets an opaque auth error.
- Services and jobs `lifecycle { ignore_changes = [template[0].containers[0].image] }`:
  CI rolls images out, terraform must not revert them.
- Two layers: a `bootstrap/` applied by hand by a project owner (APIs, service accounts,
  WIF, secret containers, registry, budget) and a root applied by CI with a deployer that
  reads no secrets and manages no project IAM. Secret *values* never pass through tfvars.
- Dev-cost architecture: [../04-architecture-definition/01-cloud-stack.md](../04-architecture-definition/01-cloud-stack.md).

## Secrets

Runtime secrets go through **GCP Secret Manager** referenced from the Cloud Run
modules — never through tfvars→plaintext env (see
[../08-security/01-secrets.md](../08-security/01-secrets.md)).
