output "network" { value = google_compute_network.vpc.id }
output "db_subnetwork" { value = google_compute_subnetwork.db.id }
output "run_subnetwork" { value = google_compute_subnetwork.run.id }
output "db_tag" { value = local.db_tag }
