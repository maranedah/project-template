output "frontend_url" {
  description = "Public frontend URL"
  value       = module.frontend.service_url
}

output "backend_url" {
  description = "Backend URL (internal ingress: reachable only from the VPC and Cloud Scheduler)"
  value       = module.backend.service_url
}

output "db_ip" {
  description = "Internal IP of the Postgres VM"
  value       = module.database.ip
}
