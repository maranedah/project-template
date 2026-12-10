variable "project_id" { type = string }
variable "region" { type = string }
variable "env" { type = string }
variable "prefix" { type = string }
variable "image" { type = string }
variable "subnetwork" { type = string }
variable "ip" { type = string }
variable "service_account" { type = string }
variable "network_tag" { type = string }

variable "machine_type" {
  type    = string
  default = "e2-micro"
}
