variable "project_id" {
  description = "GCP project id"
  type        = string
}

variable "region" {
  description = "GCP region"
  type        = string
  default     = "{{ cookiecutter.gcp_region }}"
}

variable "env" {
  description = "Environment name"
  type        = string
  default     = "dev"
}

variable "prefix" {
  description = "Resource name prefix (must equal the root's)"
  type        = string
  default     = "{{ cookiecutter.resource_prefix }}"
}

variable "db_ip" {
  description = "Internal IP of the Postgres VM (must equal the root's db_ip)"
  type        = string
  default     = "10.20.0.10"
}

variable "github_repository" {
  description = "owner/name of the only repository whose Actions may deploy"
  type        = string
}

variable "github_repository_id" {
  description = "Numeric id of that repository (survives renames; blocks a recreated namesake)"
  type        = string
}

variable "deploy_branches" {
  description = "Branches whose Actions runs may authenticate (develop deploys dev, main deploys prod)"
  type        = list(string)
  default     = ["develop", "main"]
}

variable "billing_account" {
  description = "Billing account id for the budget"
  type        = string
}

variable "budget_amount" {
  description = "Monthly budget, in budget_currency"
  type        = number
}

variable "budget_currency" {
  description = "Must be the billing account's currency"
  type        = string
}
