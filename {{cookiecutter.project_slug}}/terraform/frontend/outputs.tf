# Deterministic URL (the one registered as the OIDC redirect base); the service also
# answers on its hashed *.a.run.app URL.
output "service_url" {
  value = "https://${google_cloud_run_v2_service.frontend.name}-${data.google_project.this.number}.${var.region}.run.app"
}

data "google_project" "this" {}
