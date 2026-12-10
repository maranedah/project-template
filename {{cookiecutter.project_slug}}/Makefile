# Canonical commands — the only place commands are defined. Docs link here, never restate.
.DEFAULT_GOAL := help
SHELL := /bin/bash

-include .env
export
APP_BACKEND_PORT ?= {{ cookiecutter.backend_port }}
APP_FRONTEND_PORT ?= {{ cookiecutter.frontend_port }}
APP_DB_PORT ?= {{ cookiecutter.db_port }}

VENV := backend/.venv

help: ## List targets
	@grep -hE '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-10s %s\n", $$1, $$2}'

$(VENV): backend/requirements.txt backend/requirements-dev.txt frontend/e2e/requirements.txt
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -q -r backend/requirements.txt -r backend/requirements-dev.txt -r frontend/e2e/requirements.txt
	$(VENV)/bin/pip install -q --no-deps -e backend
	touch $(VENV)

venv: $(VENV) ## Create backend virtualenv (also used by e2e)

test: $(VENV) ## Backend unit tests, parallel (unittest classes via pytest-xdist)
	cd backend && .venv/bin/pytest -n auto

# Integration tests: a migrated, seeded template DB cloned per xdist worker (needs `make up`
# or `docker compose up -d db`). Owner URL = the compose db from the host; override with IT_OWNER_URL.
IT_WORKERS ?= 4
IT_OWNER_URL ?= postgresql+psycopg://$(or $(POSTGRES_USER),app):$(or $(POSTGRES_PASSWORD),app)@localhost:$(APP_DB_PORT)/postgres
test-integration: $(VENV) ## Integration tests on a template database (needs the compose db up)
	cd backend && APP_TEST_OWNER_URL='$(IT_OWNER_URL)' .venv/bin/pytest -m integration -n $(IT_WORKERS) --dist loadfile $(IT_ARGS)

it-key: $(VENV) ## Name of the current test-database template (CI cache key)
	cd backend && .venv/bin/python tests/integration/prepare_db.py key

lint: $(VENV) ## ruff + hexagonal import contracts + docs tree lint
	cd backend && .venv/bin/ruff check app tests && .venv/bin/lint-imports
	$(VENV)/bin/python docs/lint_docs.py

PERSONAS_VENV := tools/personas/.venv

$(PERSONAS_VENV): tools/personas/requirements.txt
	python3 -m venv $(PERSONAS_VENV)
	$(PERSONAS_VENV)/bin/pip install -q -r tools/personas/requirements.txt
	touch $(PERSONAS_VENV)

personas-venv: $(PERSONAS_VENV) ## Create the persona-harness virtualenv (docs/03-technical/07-e2e-validation/03-persona-harness.md)

build: ## Build all docker images (layer-cached; second run is near-instant)
	docker compose build

up: ## Start the full stack (db → migrate → backend → frontend)
	docker compose up -d

down: ## Stop the stack
	docker compose down

verify-integrations: $(VENV) ## Check every configured external integration (no DB writes)
	cd backend && .venv/bin/python -m app.verify_integrations

{%- if cookiecutter.auth == "password" %}

create-admin: ## First administrator: make create-admin ADMIN_EMAIL=you@example.com [ADMIN_PASSWORD=...] (stack up)
	@test -n "$(ADMIN_EMAIL)" || { echo "usage: make create-admin ADMIN_EMAIL=you@example.com"; exit 2; }
	docker compose exec $(if $(ADMIN_PASSWORD),-e ADMIN_PASSWORD=$(ADMIN_PASSWORD) -T,) backend python -m app.auth_cli create-admin --email "$(ADMIN_EMAIL)"
{%- endif %}

logs-errors: ## Tail the per-service error logs (timestamped, errors only)
	tail -n 50 backend/var/log/*-errors.log

e2e: $(VENV) ## Selenium UI suite, parallel (stack must be up)
	cd frontend/e2e && $(CURDIR)/$(VENV)/bin/pytest -n auto

verify: lint test build ## Full check: lint, tests, images, live stack, API, e2e
	docker compose up -d
	@echo "waiting for backend on :$(APP_BACKEND_PORT)..."
	@for i in $$(seq 1 45); do curl -fsS localhost:$(APP_BACKEND_PORT)/health >/dev/null 2>&1 && break; sleep 2; done
	curl -fsS localhost:$(APP_BACKEND_PORT)/health
{%- if cookiecutter.auth == "password" %}
	@test "$$(curl -s -o /dev/null -w '%{http_code}' localhost:$(APP_BACKEND_PORT)/api/items)" = 401  # items need a session
	$(MAKE) create-admin ADMIN_EMAIL=$(E2E_ADMIN_EMAIL) ADMIN_PASSWORD=$(E2E_ADMIN_PASSWORD)
	curl -fsS -c .verify-cookies -X POST localhost:$(APP_BACKEND_PORT)/api/auth/login -H 'Content-Type: application/json' \
		-d '{"email":"$(E2E_ADMIN_EMAIL)","password":"$(E2E_ADMIN_PASSWORD)"}' >/dev/null
	curl -fsS -b .verify-cookies -X POST localhost:$(APP_BACKEND_PORT)/api/items -H 'Content-Type: application/json' \
		-d '{"name":"verify","source":"make-verify"}' >/dev/null
	curl -fsS -b .verify-cookies localhost:$(APP_BACKEND_PORT)/api/items | grep -q '"verify"'
	@rm -f .verify-cookies
{%- else %}
	curl -fsS -X POST localhost:$(APP_BACKEND_PORT)/api/items -H 'Content-Type: application/json' \
		-d '{"name":"verify","source":"make-verify"}' >/dev/null
	curl -fsS localhost:$(APP_BACKEND_PORT)/api/items | grep -q '"verify"'
{%- endif %}
	curl -fsS localhost:$(APP_FRONTEND_PORT)/ >/dev/null
	$(MAKE) e2e
	@echo "── verify OK ──"

# ── infra ──
BASE_URL ?=
E2E_CLOUD_WORKERS ?= 2

smoke: ## Smoke a deployed environment: make smoke BASE_URL=https://... (CI deploy gate; curl only)
	@test -n "$(BASE_URL)" || { echo "usage: make smoke BASE_URL=https://<frontend url>"; exit 2; }
	@set -e; C="curl -fsS --retry 6 --retry-all-errors --retry-delay 5 --max-time 60"; \
	body=$$($$C "$(BASE_URL)/"); \
	echo "$$body" | grep -q '<title>{{ cookiecutter.project_name }}'; \
	code=000; \
	for i in 1 2 3 4 5 6; do \
		code=$$(curl -s -o /dev/null -w '%{http_code}' --max-time 60 "$(BASE_URL)/api/items" || true); \
		case "$$code" in 200|401|403) break;; esac; sleep 5; \
	done; \
	echo "api via frontend: HTTP $$code"; \
	case "$$code" in 200|401|403) ;; *) exit 1;; esac; \
	echo "smoke OK: $(BASE_URL)"

e2e-cloud: ## Selenium suite against a deployed URL: make e2e-cloud BASE_URL=https://... (run `make venv` first)
	@test -n "$(BASE_URL)" || { echo "usage: make e2e-cloud BASE_URL=https://<frontend url>"; exit 2; }
	cd frontend/e2e && E2E_BASE_URL=$(BASE_URL) $(or $(E2E_PYTEST),$(CURDIR)/$(VENV)/bin/pytest) -n $(E2E_CLOUD_WORKERS)

tf-check: ## terraform fmt + validate (root and bootstrap; no backend, no credentials)
	cd terraform && terraform fmt -check -recursive
	cd terraform && terraform init -backend=false -input=false >/dev/null && terraform validate
	cd terraform/bootstrap && terraform init -backend=false -input=false >/dev/null && terraform validate

.PHONY: smoke e2e-cloud tf-check
# ── end infra ──

.PHONY: help test-integration it-key venv personas-venv test lint build up down logs-errors e2e verify verify-integrations{% if cookiecutter.auth == "password" %} create-admin{% endif %}
