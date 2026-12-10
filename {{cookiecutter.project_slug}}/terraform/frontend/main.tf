# Frontend Cloud Run v2 service: nginx serving the built SPA and proxying /api to the
# internal backend through Direct VPC egress (all traffic), so Private Google Access
# routes *.run.app internally. Public entrypoint.

resource "google_cloud_run_v2_service" "frontend" {
  name                = "${var.prefix}-frontend-${var.env}"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  # Public without an allUsers binding: an org policy (iam.allowedPolicyMemberDomains)
  # rejects allUsers, and Cloud Run's invoker check can be turned off per service
  # instead. docs/03-technical/05-deployment/02-terraform.md
  invoker_iam_disabled = true

  template {
    service_account = var.service_account
    containers {
      image = var.image
      ports { container_port = 80 }
      resources {
        limits            = { cpu = "1", memory = "256Mi" }
        cpu_idle          = true
        startup_cpu_boost = true
      }
      # frontend/nginx.conf.template: upstream, its Host header, and the DNS resolver
      # (the VPC's metadata resolver; compose uses Docker's).
      env {
        name  = "API_UPSTREAM"
        value = var.api_url
      }
      env {
        name  = "API_HOST"
        value = trimprefix(var.api_url, "https://")
      }
      env {
        name  = "NGINX_RESOLVER"
        value = "169.254.169.254"
      }
    }
    vpc_access {
      network_interfaces {
        network    = var.network
        subnetwork = var.subnetwork
      }
      egress = "ALL_TRAFFIC"
    }
    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }
  }

  # CI rolls new images out with gcloud (deploy.yml); terraform sets the image only when
  # it creates the service.
  lifecycle {
    ignore_changes = [client, client_version, template[0].containers[0].image]
  }
}
