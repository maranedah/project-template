# Private network: one subnet for the Postgres VM, one for Cloud Run Direct VPC egress
# (services and jobs). Both with Private Google Access (Artifact Registry, Secret Manager,
# Storage and *.run.app internal ingress without public IPs). Cloud NAT gives the Cloud
# Run subnet internet egress (external APIs, SMTP relay); the VM gets none.

locals {
  db_tag = "${var.prefix}-db"
}

resource "google_compute_network" "vpc" {
  name                    = "${var.prefix}-${var.env}-vpc"
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "db" {
  name                     = "${var.prefix}-${var.env}-db"
  region                   = var.region
  network                  = google_compute_network.vpc.id
  ip_cidr_range            = var.db_cidr
  private_ip_google_access = true
}

resource "google_compute_subnetwork" "run" {
  name                     = "${var.prefix}-${var.env}-run"
  region                   = var.region
  network                  = google_compute_network.vpc.id
  ip_cidr_range            = var.run_cidr
  private_ip_google_access = true
}

resource "google_compute_router" "router" {
  name    = "${var.prefix}-${var.env}-router"
  region  = var.region
  network = google_compute_network.vpc.id
}

resource "google_compute_router_nat" "nat" {
  name                               = "${var.prefix}-${var.env}-nat"
  router                             = google_compute_router.router.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "LIST_OF_SUBNETWORKS"
  # Defaults (64 ports per VM to one destination ip:port, TIME_WAIT 120 s) ran out on
  # TrazaCard under bursts to the SMTP relay and looked like random mail "drops".
  # Dynamic allocation needs endpoint-independent mapping off.
  enable_dynamic_port_allocation      = true
  enable_endpoint_independent_mapping = false
  min_ports_per_vm                    = 128
  max_ports_per_vm                    = 1024
  tcp_time_wait_timeout_sec           = 30
  subnetwork {
    name                    = google_compute_subnetwork.run.id
    source_ip_ranges_to_nat = ["ALL_IP_RANGES"]
  }
  log_config {
    enable = true
    filter = "ERRORS_ONLY"
  }
}

# Postgres only from the Cloud Run egress subnet.
resource "google_compute_firewall" "db" {
  name          = "${var.prefix}-${var.env}-db-from-run"
  network       = google_compute_network.vpc.id
  direction     = "INGRESS"
  source_ranges = [var.run_cidr]
  target_tags   = [local.db_tag]
  allow {
    protocol = "tcp"
    ports    = ["5432"]
  }
}
