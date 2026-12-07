# Contributing to UniBridge

Thanks for your interest. This is a portfolio/reference project, but the
workflow mirrors a real platform team: small PRs, everything gated by CI.

## Setup

```bash
# Python (ITSM API) — creates .venv and installs dev dependencies
make test        # also runs the suite, so this verifies your setup

# Terraform (AWS foundation)
cd terraform && cp terraform.tfvars.example terraform.tfvars  # then edit: /32 IP + email
terraform init && terraform validate

# Full local stack (Docker required)
cp monitoring/.env.example monitoring/.env   # set GRAFANA_ADMIN_PASSWORD
make stack-up
```

## Before opening a PR

Run the same checks CI runs:

```bash
make lint        # ruff check automation/itsm_api
make test        # pytest with coverage (must stay >= 80%)
make fmt-check   # terraform fmt -check -recursive
make tf-validate # terraform validate
```

CI (`.github/workflows/ci-cd.yml`) additionally runs Trivy on the Terraform,
`promtool`/`amtool` config checks, a Grafana dashboard JSON check, and a
Docker image build. All must pass.

## Ground rules

- **Never commit secrets**: `*.tfvars`, `*.tfstate`, `.env` are git-ignored —
  keep it that way. Use env vars (`GRAFANA_ADMIN_PASSWORD`, …) and IAM roles.
- **Terraform is the source of truth**: change infrastructure in code and
  review the `terraform plan` output; don't hand-edit the AWS Console.
- **Tests travel with code**: new auditor checks or API behaviour need a test
  in `automation/itsm_api/test_*.py`. Tests must run offline (fake Boto3
  clients, temp SQLite DB) — no real AWS calls.
- Keep PRs focused; update `CHANGELOG.md` and this README if behaviour,
  endpoints, or ports change.
