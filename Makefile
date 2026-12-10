# Template maintenance commands. The generated project has its own Makefile.
.DEFAULT_GOAL := help
SHELL := /bin/bash
VENV := .venv

help: ## List targets
	@grep -hE '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-10s %s\n", $$1, $$2}'

$(VENV): tests/requirements.txt
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -q -r tests/requirements.txt
	touch $(VENV)

bake: $(VENV) ## Generate the default project into .bake/
	rm -rf .bake && $(VENV)/bin/cookiecutter --no-input -o .bake . project_name="Demo Bake"

test: $(VENV) ## Bake every profile in tests/profiles.json; lint + unit-test each
	$(VENV)/bin/python tests/bake_test.py

.PHONY: help bake test
