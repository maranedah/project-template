variable "region" { type = string }
variable "env" { type = string }
variable "prefix" { type = string }

variable "db_cidr" {
  type    = string
  default = "10.20.0.0/28"
}

variable "run_cidr" {
  description = "Cloud Run Direct VPC egress range (two IPs per instance)"
  type        = string
  default     = "10.20.16.0/24"
}
