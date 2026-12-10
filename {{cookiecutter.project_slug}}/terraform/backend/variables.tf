variable "project_id" { type = string }
variable "region" { type = string }
variable "env" { type = string }
variable "prefix" { type = string }
variable "image" { type = string }
variable "migrate_image" { type = string }
variable "network" { type = string }
variable "subnetwork" { type = string }

variable "urls" {
  description = "Deterministic Cloud Run URLs: backend, frontend"
  type        = map(string)
}

variable "sa" {
  description = "Service account emails by workload (created in ../bootstrap)"
  type        = map(string)
}

variable "config" {
  description = "Non-secret APP_* settings"
  type        = map(string)
}

variable "periodic" {
  description = "Cloud Scheduler jobs: cadence name => cron"
  type        = map(string)
  default     = {}
}

variable "scheduler_region" {
  description = "Cloud Scheduler is not offered in every region (not in southamerica-west1)"
  type        = string
}
