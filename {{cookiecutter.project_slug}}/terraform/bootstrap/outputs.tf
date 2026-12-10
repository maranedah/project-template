output "wif_provider" {
  description = "GitHub secret GCP_WIF_PROVIDER"
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "deployer_service_account" {
  description = "GitHub secret GCP_WIF_SERVICE_ACCOUNT"
  value       = google_service_account.sa["deployer"].email
}

output "registry" {
  description = "Image registry prefix"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}
