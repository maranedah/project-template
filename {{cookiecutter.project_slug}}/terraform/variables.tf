variable "project_id" {
  description = "GCP project id (one project per environment)"
  type        = string
}

variable "region" {
  description = "GCP region"
  type        = string
  default     = "{{ cookiecutter.gcp_region }}"
}

variable "scheduler_region" {
  description = "Cloud Scheduler is not offered in every region (not in southamerica-west1); it only stores the calendar"
  type        = string
  default     = "southamerica-east1"
}

variable "env" {
  description = "Environment name: dev | prod"
  type        = string
  default     = "dev"
}

variable "prefix" {
  description = "Resource name prefix (must equal the bootstrap prefix)"
  type        = string
  default     = "{{ cookiecutter.resource_prefix }}"
}

variable "backend_image" {
  description = "Backend image (API{% if cookiecutter.use_worker == "yes" %}, worker{% endif %}, seed, verify jobs), pinned by digest by CI"
  type        = string
}

variable "migrate_image" {
  description = "Migrations image (backend/db), pinned by digest by CI"
  type        = string
}

variable "frontend_image" {
  description = "Frontend image (nginx + built SPA), pinned by digest by CI"
  type        = string
}

variable "db_ip" {
  description = "Internal IP of the Postgres VM; the database-url secret points at it"
  type        = string
  default     = "10.20.0.10"
}

variable "config" {
  description = "Non-secret APP_* settings (env/<env>.tfvars). Secrets come from Secret Manager."
  type        = map(string)
}

variable "periodic_cadences" {
  description = "Cloud Scheduler jobs: cadence name => cron. Each calls POST /tasks/periodic/<name> on the backend; keep the names equal to the cadences the code serves."
  type        = map(string)
  default     = {}
}
