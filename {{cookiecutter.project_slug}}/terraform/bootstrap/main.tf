# Bootstrap: identity, secrets and stateful foundations. Applied once (and on change)
# by a project owner from a workstation, never by CI. State in the same bucket as the
# root, prefix "bootstrap" (docs/03-technical/05-deployment/02-terraform.md). The root
# (../) is what CI applies.
#   terraform init -backend-config="bucket=<project>-tf-state"
#   terraform apply -var-file=dev.tfvars
terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
  backend "gcs" {
    prefix = "bootstrap"
  }
}

provider "google" {
  project               = var.project_id
  region                = var.region
  billing_project       = var.project_id
  user_project_override = true
}

data "google_project" "this" {}

locals {
  apis = toset([
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "cloudscheduler.googleapis.com",
    "compute.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "serviceusage.googleapis.com",
    "storage.googleapis.com",
    "sts.googleapis.com",
  ])

  # Runtime identities (one per workload) and the CI deployer.
  service_accounts = {
    backend   = "Backend (Cloud Run)"
{%- if cookiecutter.use_worker == "yes" %}
    worker    = "Worker (Cloud Run worker pool)"
{%- endif %}
    jobs      = "Migrations, seed, verify (Cloud Run jobs)"
    frontend  = "Frontend (Cloud Run)"
    db        = "Postgres VM"
    scheduler = "Cloud Scheduler"
    deployer  = "GitHub Actions (terraform apply, rollouts)"
  }

  # Workloads that read the app secrets.
  app_workloads = [{% if cookiecutter.use_worker == "yes" %}"worker", {% endif %}"backend", "jobs"]

  # Secret containers: values are added out of band with
  # `gcloud secrets versions add --data-file=-`, so they never reach state or tfvars
  # (except the ones marked "generated below", which are machine-made).
  secrets = merge(
    # db-password, database-url and tasks-token are generated below; the deployer reads
    # tasks-token to feed Cloud Scheduler. database-url: postgresql+psycopg://app:<pw>@<db ip>:5432/app
    { "db-password" = ["db"] },
    { "database-url" = local.app_workloads },
    { "tasks-token" = concat(local.app_workloads, ["deployer"]) },
{%- if cookiecutter.mail == "smtp" %}
    { "smtp-password" = local.app_workloads },
{%- elif cookiecutter.mail == "graph" %}
    { "graph-client-secret" = local.app_workloads },
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_entra == "yes" %}
    { "entra-client-secret" = local.app_workloads },
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_google == "yes" %}
    { "google-client-secret" = local.app_workloads },
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_claveunica == "yes" %}
    # claveunica-client-secret stays empty until ClaveÚnica delivers credentials.
    { "claveunica-client-secret" = local.app_workloads },
{%- endif %}
{%- if cookiecutter.use_storage == "yes" %}
    { "storage-access-key" = local.app_workloads, "storage-secret-key" = local.app_workloads }, # HMAC key, generated below
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}
    { "firmagob-api-token" = local.app_workloads, "firmagob-secret" = local.app_workloads },
{%- endif %}
  )
  secret_access = merge([
    for s, sas in local.secrets : { for sa in sas : "${s}/${sa}" => { secret = s, sa = sa } }
  ]...)

  deployer_project_roles = toset([
    "roles/run.admin",
    "roles/compute.networkAdmin",
    "roles/compute.securityAdmin",
    "roles/compute.instanceAdmin.v1",
    "roles/cloudscheduler.admin",
    "roles/serviceusage.serviceUsageConsumer",
  ])
  # The deployer may attach these identities to the workloads it deploys, and no other.
  attachable = toset([for k in keys(local.service_accounts) : k if k != "deployer"])
}

resource "google_project_service" "apis" {
  for_each           = local.apis
  service            = each.value
  disable_on_destroy = false
}

# --- Service accounts -----------------------------------------------------------------

resource "google_service_account" "sa" {
  for_each     = local.service_accounts
  account_id   = "${var.prefix}-${each.key}"
  display_name = "{{ cookiecutter.project_name }} ${each.value}"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "deployer" {
  for_each = local.deployer_project_roles
  project  = var.project_id
  role     = each.value
  member   = google_service_account.sa["deployer"].member
}

resource "google_service_account_iam_member" "deployer_act_as" {
  for_each           = local.attachable
  service_account_id = google_service_account.sa[each.value].name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.sa["deployer"].member
}

resource "google_project_iam_member" "db_logs" {
  for_each = toset(["roles/logging.logWriter", "roles/monitoring.metricWriter"])
  project  = var.project_id
  role     = each.value
  member   = google_service_account.sa["db"].member
}

# --- Workload Identity Federation: GitHub Actions of one repository only --------------

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  display_name                       = "GitHub OIDC"
  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository"    = "assertion.repository"
    "attribute.repository_id" = "assertion.repository_id"
    "attribute.ref"           = "assertion.ref"
  }
  # This repository only, and only its deploying branches (develop -> dev, main -> prod);
  # pull-request runs cannot authenticate by design. A branch not listed fails with an
  # opaque auth error.
  attribute_condition = "assertion.repository_id == '${var.github_repository_id}' && assertion.repository == '${var.github_repository}' && assertion.ref in [${join(", ", [for b in var.deploy_branches : "'refs/heads/${b}'"])}]"
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "deployer_wif" {
  service_account_id = google_service_account.sa["deployer"].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}

# --- Terraform state (bucket created by hand before the first init) ------------------

resource "google_storage_bucket_iam_member" "deployer_state" {
  bucket = "${var.project_id}-tf-state"
  role   = "roles/storage.objectAdmin"
  member = google_service_account.sa["deployer"].member
}

# --- Artifact Registry ----------------------------------------------------------------

resource "google_artifact_registry_repository" "images" {
  repository_id = var.prefix
  location      = var.region
  format        = "DOCKER"
  description   = "{{ cookiecutter.project_name }} images and a postgres mirror for the VM without internet"

  cleanup_policy_dry_run = false
  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 5
    }
  }
  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      older_than = "1209600s"
    }
  }
  # The environment tags (:dev, :prod), :buildcache and the postgres mirror must survive.
  cleanup_policies {
    id     = "keep-tagged"
    action = "KEEP"
    condition {
      tag_state    = "TAGGED"
      tag_prefixes = ["dev", "prod", "buildcache", "16"]
    }
  }
  depends_on = [google_project_service.apis]
}

resource "google_artifact_registry_repository_iam_member" "deployer_push" {
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  # repoAdmin, on this repository only: moving the `:dev` tag to the deployed image needs
  # artifactregistry.tags.delete, which the writer role lacks.
  role   = "roles/artifactregistry.repoAdmin"
  member = google_service_account.sa["deployer"].member
}

resource "google_artifact_registry_repository_iam_member" "db_pull" {
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.reader"
  member     = google_service_account.sa["db"].member
}

# --- Secret Manager -------------------------------------------------------------------

resource "google_secret_manager_secret" "s" {
  for_each  = local.secrets
  secret_id = "${var.prefix}-${each.key}"
  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "access" {
  for_each  = local.secret_access
  secret_id = google_secret_manager_secret.s[each.value.secret].id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.sa[each.value.sa].member
}

# Machine-made values: random tokens that live in this state and in Secret Manager only
# (never output). The state bucket is private to the project owners and the deployer.
resource "random_password" "db" {
  length  = 32
  special = false
}

resource "google_secret_manager_secret_version" "db_password" {
  secret      = google_secret_manager_secret.s["db-password"].id
  secret_data = random_password.db.result
}

resource "google_secret_manager_secret_version" "database_url" {
  secret      = google_secret_manager_secret.s["database-url"].id
  secret_data = "postgresql+psycopg://app:${random_password.db.result}@${var.db_ip}:5432/app"
}

resource "random_password" "tasks_token" {
  length  = 48
  special = false
}

resource "google_secret_manager_secret_version" "tasks_token" {
  secret      = google_secret_manager_secret.s["tasks-token"].id
  secret_data = random_password.tasks_token.result
}
{%- if cookiecutter.use_storage == "yes" %}

# --- File bucket + S3 (HMAC) access ---------------------------------------------------

resource "google_storage_bucket" "files" {
  name                        = "${var.project_id}-files"
  location                    = upper(var.region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  versioning {
    enabled = true
  }
  lifecycle {
    prevent_destroy = true
  }
  depends_on = [google_project_service.apis]
}

# The app reaches the bucket through the S3 API with an HMAC key of this account.
resource "google_service_account" "storage" {
  account_id   = "${var.prefix}-storage"
  display_name = "{{ cookiecutter.project_name }} storage (HMAC)"
  depends_on   = [google_project_service.apis]
}

resource "google_storage_bucket_iam_member" "storage" {
  for_each = toset(["roles/storage.objectUser", "roles/storage.legacyBucketReader"])
  bucket   = google_storage_bucket.files.name
  role     = each.value
  member   = google_service_account.storage.member
}

resource "google_storage_hmac_key" "storage" {
  service_account_email = google_service_account.storage.email
}

resource "google_secret_manager_secret_version" "storage_access_key" {
  secret      = google_secret_manager_secret.s["storage-access-key"].id
  secret_data = google_storage_hmac_key.storage.access_id
}

resource "google_secret_manager_secret_version" "storage_secret_key" {
  secret      = google_secret_manager_secret.s["storage-secret-key"].id
  secret_data = google_storage_hmac_key.storage.secret
}
{%- endif %}

# --- Budget (amount in the billing account's currency) --------------------------------

resource "google_billing_budget" "monthly" {
  billing_account = var.billing_account
  display_name    = "${var.prefix}-${var.env}-monthly"
  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }
  amount {
    specified_amount {
      currency_code = var.budget_currency
      units         = tostring(var.budget_amount)
    }
  }
  threshold_rules {
    threshold_percent = 0.8
  }
  threshold_rules {
    threshold_percent = 1.0
  }
  depends_on = [google_project_service.apis]
}
