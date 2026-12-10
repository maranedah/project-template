# Disposable Postgres: e2-micro, Container-Optimized OS, postgres:16 mirrored into
# Artifact Registry (no public IP, no internet). Data lives on the boot disk: recreating
# the VM resets the database; the deploy workflow's `seed` flag reloads the demo data.
# Owner `app` / database `app` as in docker-compose.yml; the password is read from Secret
# Manager at boot (`latest`): after rotating it, restart the VM.
# For production data use Cloud SQL or add a persistent disk and backups
# (docs/03-technical/05-deployment/03-backup-restore.md).

resource "google_compute_address" "db" {
  name         = "${var.prefix}-${var.env}-db"
  region       = var.region
  subnetwork   = var.subnetwork
  address_type = "INTERNAL"
  address      = var.ip
}

resource "google_compute_instance" "db" {
  name                      = "${var.prefix}-${var.env}-db"
  zone                      = "${var.region}-a"
  machine_type              = var.machine_type
  tags                      = [var.network_tag]
  allow_stopping_for_update = true

  boot_disk {
    initialize_params {
      image = "cos-cloud/cos-stable"
      size  = 10
      type  = "pd-balanced"
    }
  }

  network_interface {
    subnetwork = var.subnetwork
    network_ip = google_compute_address.db.address
    # No access_config: no external IP.
  }

  service_account {
    email  = var.service_account
    scopes = ["cloud-platform"]
  }

  shielded_instance_config {
    enable_secure_boot = true
  }

  metadata = {
    google-logging-enabled = "true"
    startup-script = templatefile("${path.module}/startup.sh.tftpl", {
      project_id = var.project_id
      image      = var.image
      registry   = split("/", var.image)[0]
      prefix     = var.prefix
    })
  }

  lifecycle {
    # The cos-stable family moves; following it would recreate the VM (and reset the DB).
    ignore_changes = [boot_disk[0].initialize_params[0].image]
  }
}
