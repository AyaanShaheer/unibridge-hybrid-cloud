# UniBridge developer shortcuts — run `make help` for options.
.PHONY: help test lint fmt-check tf-validate tf-fmt stack-up stack-down api-run

PY ?= python3
VENV := .venv
PIP := $(VENV)/bin/pip
PYTEST := $(VENV)/bin/python -m pytest
RUFF := $(VENV)/bin/ruff

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

$(VENV)/bin/activate:
	$(PY) -m venv $(VENV)
	$(PIP) install -q -r automation/itsm_api/requirements-dev.txt

test: $(VENV)/bin/activate ## Run the ITSM API test suite with coverage
	$(PYTEST) automation/itsm_api --cov=automation/itsm_api --cov-report=term-missing

lint: $(VENV)/bin/activate ## Lint the Python API with Ruff
	$(RUFF) check automation/itsm_api

fmt-check: ## Check Terraform formatting
	cd terraform && terraform fmt -check -diff -recursive

tf-validate: ## Validate Terraform configuration (no backend/AWS needed)
	cd terraform && terraform init -backend=false && terraform validate

stack-up: ## Start the full observability + ITSM stack (Docker required)
	@test -f monitoring/.env || (echo "Create monitoring/.env first: cp monitoring/.env.example monitoring/.env" && exit 1)
	cd monitoring && docker compose up -d --build

stack-down: ## Stop the stack
	cd monitoring && docker compose down

api-run: $(VENV)/bin/activate ## Run the ITSM API locally (no Docker needed)
	cd automation/itsm_api && DB_PATH=$(PWD)/.local-incidents.db $(VENV)/bin/uvicorn main:app --reload --port 8000
