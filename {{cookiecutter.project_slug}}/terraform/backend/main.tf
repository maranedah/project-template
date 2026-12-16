# Backend on Cloud Run v2: API service (scale to zero, internal ingress, Direct VPC
# egress){% if cookiecutter.use_worker == "yes" %}, worker pool (polls the Postgres lease queue){% endif %}, migrate / seed /
# verify-integrations jobs, and Cloud Scheduler for the periodic tasks. Secrets are
# Secret Manager references, never plaintext env (docs/03-technical/08-security/01-secrets.md).
# Instances read secrets as `latest` when they start: after rotating one, roll a new
# revision.

locals {
  # Env shared by the API{% if cookiecutter.use_worker == "yes" %}, worker{% endif %} and jobs: non-secret config from env/<env>.tfvars plus
  # the URLs that only exist in the cloud.
  env = merge(var.config, {
    APP_ENV             = var.env
    APP_PUBLIC_BASE_URL = var.urls["frontend"]
    # Scale-to-zero instances do not run an in-process scheduler: Cloud Scheduler drives
    # the periodic tasks instead (below).
    APP_SCHEDULER_ENABLED = "false"
{%- if cookiecutter.use_storage == "yes" %}
    # Created by ../bootstrap (deterministic name).
    APP_STORAGE_BUCKET = "${var.project_id}-files"
{%- endif %}
  })

  # env var -> secret id (prefix added below). Only the layers this project was
  # generated with. Containers are created in ../bootstrap.
  secrets = merge(
    { APP_DATABASE_URL = "database-url", APP_TASKS_TOKEN = "tasks-token" },
{%- if cookiecutter.mail == "smtp" %}
    { APP_SMTP_PASSWORD = "smtp-password" },
{%- elif cookiecutter.mail == "graph" %}
    { APP_GRAPH_CLIENT_SECRET = "graph-client-secret" },
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_entra == "yes" %}
    { APP_ENTRA_CLIENT_SECRET = "entra-client-secret" },
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_google == "yes" %}
    { APP_GOOGLE_CLIENT_SECRET = "google-client-secret" },
{%- endif %}
{%- if cookiecutter.auth == "password" and cookiecutter.use_claveunica == "yes" %}
    { APP_CLAVEUNICA_CLIENT_SECRET = "claveunica-client-secret" },
{%- endif %}
{%- if cookiecutter.use_storage == "yes" %}
    { APP_STORAGE_ACCESS_KEY = "storage-access-key", APP_STORAGE_SECRET_KEY = "storage-secret-key" },
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}
    { APP_FIRMAGOB_API_TOKEN = "firmagob-api-token", APP_FIRMAGOB_SECRET = "firmagob-secret" },
{%- endif %}
  )
  # The sync URL (alembic) is the same URL with the psycopg driver.
  secrets_app = merge(local.secrets, { APP_DATABASE_SYNC_URL = "database-url" })

  jobs = {
    seed = {
      image   = var.image
      env     = local.env
      secrets = local.secrets_app
      command = ["python", "-m", "app.seed"]
    }
    verify-integrations = {
      image   = var.image
      env     = local.env
      secrets = local.secrets_app
      command = ["python", "-m", "app.verify_integrations"]
    }
    # The migrations image runs `alembic upgrade head` by default (backend/db/Dockerfile).
    migrate = {
      image   = var.migrate_image
      env     = {}
      secrets = { APP_DATABASE_SYNC_URL = "database-url" }
      command = null
    }
  }
}

resource "google_cloud_run_v2_service" "backend" {
  name                = "${var.prefix}-backend-${var.env}"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  deletion_protection = false
  # Internal ingress is the boundary (frontend nginx, Cloud Scheduler); the frontend
  # cannot mint ID tokens. Callers authenticate in the app (session, APP_TASKS_TOKEN).
  invoker_iam_disabled = true

  template {
    service_account = var.sa["backend"]
    timeout         = "120s"
    containers {
      image = var.image
      ports { container_port = 8000 }
      resources {
        limits            = { cpu = "1", memory = "512Mi" }
        cpu_idle          = true # bill CPU only while serving requests
        startup_cpu_boost = true # faster cold starts
      }
      dynamic "env" {
        for_each = local.env
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.secrets_app
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = "${var.prefix}-${env.value}"
              version = "latest"
            }
          }
        }
      }
      startup_probe {
        http_get { path = "/health" }
        period_seconds    = 2
        failure_threshold = 30
      }
    }
    vpc_access {
      network_interfaces {
        network    = var.network
        subnetwork = var.subnetwork
      }
      egress = "ALL_TRAFFIC"
    }
    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }
  }
  # CI rolls new images out with gcloud (deploy.yml): terraform sets the image only when it
  # creates the service, and ignores the fields gcloud stamps.
  lifecycle {
    ignore_changes = [client, client_version, template[0].containers[0].image]
  }
}
{%- if cookiecutter.use_worker == "yes" %}

# The worker is a polling loop (app/worker.py), not an HTTP server: a Cloud Run worker
# pool, always on (no scale to zero), no ingress, no health port. It claims jobs from
# the Postgres lease queue.
resource "google_cloud_run_v2_worker_pool" "worker" {
  name                = "${var.prefix}-worker-${var.env}"
  location            = var.region
  deletion_protection = false

  template {
    service_account = var.sa["worker"]
    containers {
      image   = var.image
      command = ["python", "-m", "app.worker"]
      resources {
        limits = { cpu = "1", memory = "512Mi" }
      }
      dynamic "env" {
        for_each = local.env
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.secrets_app
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = "${var.prefix}-${env.value}"
              version = "latest"
            }
          }
        }
      }
    }
    vpc_access {
      network_interfaces {
        network    = var.network
        subnetwork = var.subnetwork
      }
      egress = "ALL_TRAFFIC"
    }
  }
  scaling {
    manual_instance_count = 1
  }

  lifecycle {
    ignore_changes = [client, client_version, template[0].containers[0].image]
  }
}
{%- endif %}

# Cloud Scheduler: one job per periodic cadence. The backend is internal-only and has no
# invoker check, so the call carries the shared APP_TASKS_TOKEN as a bearer (the app
# verifies it). The token comes from Secret Manager (bootstrap generates it); it ends up
# in this root's state, which is why the state bucket stays private.
data "google_secret_manager_secret_version_access" "tasks_token" {
  count  = length(var.periodic) > 0 ? 1 : 0
  secret = "${var.prefix}-tasks-token"
}

resource "google_cloud_scheduler_job" "periodic" {
  for_each         = var.periodic
  name             = "${var.prefix}-periodic-${each.key}-${var.env}"
  region           = var.scheduler_region
  schedule         = each.value
  time_zone        = "{{ cookiecutter.timezone }}"
  attempt_deadline = "300s"
  retry_config {
    retry_count = 0 # the next tick is the retry
  }
  http_target {
    http_method = "POST"
    uri         = "${var.urls["backend"]}/tasks/periodic/${each.key}"
    headers = {
      "Content-Type"  = "application/json"
      "Authorization" = "Bearer ${data.google_secret_manager_secret_version_access.tasks_token[0].secret_data}"
    }
    body = base64encode("{}")
  }
}

# Migrations, seed and integration check: run by CI after each apply
# (`gcloud run jobs execute --wait`); `verify-integrations` takes its args at execution time.
resource "google_cloud_run_v2_job" "job" {
  for_each            = local.jobs
  name                = "${var.prefix}-${each.key}-${var.env}"
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1
    template {
      service_account = var.sa["jobs"]
      timeout         = "1800s"
      max_retries     = 0
      containers {
        image   = each.value.image
        command = each.value.command # `--args` at execution time appends arguments
        resources {
          limits = { cpu = "1", memory = "512Mi" }
        }
        dynamic "env" {
          for_each = each.value.env
          content {
            name  = env.key
            value = env.value
          }
        }
        dynamic "env" {
          for_each = each.value.secrets
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = "${var.prefix}-${env.value}"
                version = "latest"
              }
            }
          }
        }
      }
      vpc_access {
        network_interfaces {
          network    = var.network
          subnetwork = var.subnetwork
        }
        egress = "ALL_TRAFFIC"
      }
    }
  }
  lifecycle {
    ignore_changes = [client, client_version, template[0].template[0].containers[0].image]
  }
}
