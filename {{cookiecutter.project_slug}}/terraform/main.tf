# Root: provider + module calls, applied by CI (.github/workflows/deploy.yml). State bucket
# injected at init: terraform init -backend-config="bucket=<project>-tf-state".
# Identities, secrets, registry, buckets and budget live in ./bootstrap (applied by a
# project owner); this root only references them by their deterministic names.
# Layers and gotchas: docs/03-technical/05-deployment/02-terraform.md
terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
  backend "gcs" {}
}

provider "google" {
  project = var.project_id
  region  = var.region
}

data "google_project" "this" {}

locals {
  registry = "${var.region}-docker.pkg.dev/${var.project_id}/${var.prefix}"
  # Deterministic Cloud Run URLs (https://<service>-<project number>.<region>.run.app):
  # known before the services exist, so backend and frontend can name each other.
  url = {
    for s in ["backend", "frontend"] :
    s => "https://${var.prefix}-${s}-${var.env}-${data.google_project.this.number}.${var.region}.run.app"
  }
  sa = {
    for k in [{% if cookiecutter.use_worker == "yes" %}"worker", {% endif %}"backend", "jobs", "frontend", "db", "scheduler"] :
    k => "${var.prefix}-${k}@${var.project_id}.iam.gserviceaccount.com"
  }
}

module "network" {
  source = "./network"
  region = var.region
  env    = var.env
  prefix = var.prefix
}

module "database" {
  source          = "./database"
  project_id      = var.project_id
  region          = var.region
  env             = var.env
  prefix          = var.prefix
  image           = "${local.registry}/postgres:16"
  subnetwork      = module.network.db_subnetwork
  ip              = var.db_ip
  service_account = local.sa["db"]
  network_tag     = module.network.db_tag
}

module "backend" {
  source           = "./backend"
  project_id       = var.project_id
  region           = var.region
  scheduler_region = var.scheduler_region
  env              = var.env
  prefix           = var.prefix
  image            = var.backend_image
  migrate_image    = var.migrate_image
  network          = module.network.network
  subnetwork       = module.network.run_subnetwork
  urls             = local.url
  sa               = local.sa
  config           = var.config
  periodic         = var.periodic_cadences
  depends_on       = [module.database]
}

module "frontend" {
  source          = "./frontend"
  project_id      = var.project_id
  region          = var.region
  env             = var.env
  prefix          = var.prefix
  image           = var.frontend_image
  network         = module.network.network
  subnetwork      = module.network.run_subnetwork
  api_url         = local.url["backend"]
  service_account = local.sa["frontend"]
}
