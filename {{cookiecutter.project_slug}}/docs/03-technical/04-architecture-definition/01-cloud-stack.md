# Cloud stack

Read this when: touching infra, or deciding where a new capability runs.

## Stack (GCP)

| Piece | Choice | Notes |
|---|---|---|
| Compute | Cloud Run v2 (`terraform/backend`, `terraform/frontend`) | scale-to-zero; `cpu_idle=true`, `startup_cpu_boost=true` |
| Database | Postgres on an e2-micro COS VM (`terraform/database`) | fixed internal IP, no public IP; disposable (see below) |
| Network | VPC + Direct VPC egress subnet + Cloud NAT (`terraform/network`) | no VPC connector |
| Files | {% if cookiecutter.use_storage == "yes" %}GCS bucket through the S3 API (HMAC key){% else %}not generated (`use_storage=no`){% endif %} | MinIO locally |
| Schedules | Cloud Scheduler → `POST /tasks/periodic/<cadence>` | `Authorization: Bearer APP_TASKS_TOKEN` |
| Jobs | Cloud Run jobs `migrate`, `seed`, `verify-integrations` | run by CI after each apply |

## Serverless considerations

- Nothing in-process survives scale-to-zero: no background threads, no in-memory
  cron — schedule via Cloud Scheduler hitting an endpoint.
- Cold starts: keep images slim (multi-stage builds), avoid heavy imports at startup.

## Low-cost dev profile (TrazaCard, ~free when idle)

- **Postgres on an `e2-micro` Container-Optimized OS VM** instead of Cloud SQL: fixed
  internal IP, no public IP, `postgres:<major>` mirrored into Artifact Registry (the VM has
  no internet), password read from Secret Manager at boot. Disposable: recreating the VM
  empties it, then run the deploy with the seed flag. Keep Cloud SQL for prod.
- **Cloud Run scale to zero.** Only the frontend (nginx) is public; the backend uses
  `INGRESS_TRAFFIC_INTERNAL_ONLY` and is reached over **Direct VPC egress** from the
  frontend's `/api` proxy. Cloud NAT only for that subnet.
- **Periodic tasks by Cloud Scheduler over HTTP**; the in-process scheduler is off
  (`APP_SCHEDULER_ENABLED=false`). One job per cadence in `env/<env>.tfvars`; keep the
  names equal to the cadences the code serves (a unit test should assert it). Region:
  [../05-deployment/02-terraform.md](../05-deployment/02-terraform.md).
- **CI S3 stand-in:** a `moto` server ([../05-deployment/01-cicd.md](../05-deployment/01-cicd.md)).
- Migrate, seed and verify run as **Cloud Run jobs**; migrations use the small
  `backend/db` image.

## Workers for long tasks (>30 s or retryable)

Included but disabled: a Postgres lease queue (`FOR UPDATE SKIP LOCKED`, lease +
max-attempts in `backend/app/infrastructure/persistence/job_queue.py`) and a worker
loop (`backend/app/worker.py`). The API only enqueues (202 + poll); the worker claims.
{% if cookiecutter.use_worker == "yes" %}Deployed as a Cloud Run **worker pool** (an always-on instance with no HTTP port; the
loop is not a web server).{% else %}Generated without it (`use_worker=no`).{% endif %}

Deploy variants seen in prior projects: same image as a second Cloud Run service
(CPU-light jobs) · GCE Spot VMs started/stopped around the queue (heavy/scraping) ·
dedicated image with its own Dockerfile when deps are heavy (GPU/ML — split the
image, cache model files in a volume).
