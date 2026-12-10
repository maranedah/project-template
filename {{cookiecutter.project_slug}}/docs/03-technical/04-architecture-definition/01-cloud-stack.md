# Cloud stack

Read this when: touching infra, or deciding where a new capability runs.

## Stack (GCP)

| Piece | Choice | Notes |
|---|---|---|
| Compute | Cloud Run v2 (`terraform/backend`, `terraform/frontend`) | scale-to-zero; `cpu_idle=true`, `startup_cpu_boost=true` |
| Storage | GCS through its S3 API (HMAC keys; `APP_STORAGE_*`) | MinIO in compose, in-memory twin in tests: [connectors](../01-project-organization/02-connectors.md) |
| DB | <!-- FILL: Cloud SQL / VM postgres --> | compose `db` locally |
| Network | <!-- FILL: default / VPC connector if private DB --> | |

## Serverless considerations

- Nothing in-process survives scale-to-zero: no background threads, no in-memory
  cron — schedule via Cloud Scheduler hitting an endpoint.
- Cold starts: keep images slim (multi-stage builds), avoid heavy imports at startup.

## Low-cost dev profile (TrazaCard, ~free when idle)

- **Postgres on an `e2-micro` Container-Optimized OS VM** instead of Cloud SQL: fixed
  internal IP, no public IP, `postgres:<major>` mirrored into Artifact Registry (the VM has
  no internet), roles created at boot from Secret Manager. Disposable: recreating the VM
  empties it, then run the deploy with the seed flag. Keep Cloud SQL for prod.
- **Cloud Run scale to zero** for frontend, API, worker, fakes. Only the frontend is public;
  API, worker and fakes use `INGRESS_TRAFFIC_INTERNAL_ONLY`, reached over **Direct VPC
  egress** (a subnet, no connector) from the frontend. Cloud NAT only for that subnet.
- **Worker driven by Cloud Scheduler over HTTP** with an OIDC ID token (scheduler service
  account has `run.invoker` on the worker); the in-process scheduler is off. One job per
  cadence, and a unit test asserts the cadences equal the task list in code. Scheduler's
  region: [../05-deployment/02-terraform.md](../05-deployment/02-terraform.md).
- **CI S3 stand-in:** a `moto` server ([../05-deployment/01-cicd.md](../05-deployment/01-cicd.md)).
- Migrate, seed and verify run as **Cloud Run jobs** from the backend image.

## Workers for long tasks (>30 s or retryable)

Included but disabled: a Postgres lease queue (`FOR UPDATE SKIP LOCKED`, lease +
max-attempts in `backend/app/infrastructure/persistence/job_queue.py`) and a worker
loop (`backend/app/worker.py`). The API only enqueues (202 + poll); the worker claims.
Enable by uncommenting the `worker` service in `docker-compose.yml`.

Deploy variants seen in prior projects: same image as a second Cloud Run service
(CPU-light jobs) · GCE Spot VMs started/stopped around the queue (heavy/scraping) ·
dedicated image with its own Dockerfile when deps are heavy (GPU/ML — split the
image, cache model files in a volume).
