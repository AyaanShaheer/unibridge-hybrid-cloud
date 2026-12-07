# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [2.0.0] — 2026-12-07

CV/portfolio hardening release: same architecture, production-grade hygiene.

### Added
- FastAPI: `GET /api/v1/stats` (counts by priority/state, SLA breaches, MTTR),
  `GET /ready` readiness probe, `GET /metrics` Prometheus exposition.
- Pagination + enum validation on `GET /api/v1/incidents`; computed SLA fields
  (`sla_due_at`, `sla_breached`, `elapsed_mins`) on every incident.
- 8 new offline tests (auditor fakes, DR drill with in-memory S3, stats/
  metrics/pagination/validation) — 10 tests total, ~87% coverage.
- Ruff lint + pytest-cov (≥80% gate) in CI; coverage report artifact.
- `Makefile`, `pyproject.toml`, `requirements-dev.txt`, `LICENSE`,
  `CONTRIBUTING.md`, `SECURITY.md`, this changelog.

### Changed
- FastAPI startup migrated from deprecated `@app.on_event` to `lifespan`.
- Incident numbers derived from `MAX(number)` under a write lock (no more
  `COUNT(*)` collisions after deletions / concurrent webhooks).
- Grafana admin password now from `monitoring/.env` (was hard-coded).
- CI: least-privilege `permissions`, concurrency cancellation, pip caching,
  `docker compose config` validation.

### Fixed
- **Grafana dashboard drift**: the full 6-panel SLA dashboard was stranded in
  `grafana/provisioning/dashboards/` (never loaded); the older 4-panel copy
  in `grafana/dashboards/` is now the single deployed version.
- AWS auditor: IPv6 `::/0` exposure now detected; all-traffic SG rules
  (missing port fields) no longer crash the range check.
- Terraform variables `my_ip_cidr` / `alert_email` now validated.

## [1.0.0] — initial release

- Terraform AWS foundation (`eu-west-2`): Multi-AZ VPC, SG + NACL, S3 Gateway
  Endpoint, Flow Logs to S3, IMDSv2, SSM-only access, $5/mo FinOps budget.
- Containerised observability: NGINX HA edge LB, Prometheus, Blackbox +
  Node Exporter, Alertmanager, provisioned Grafana SLA dashboard.
- FastAPI ITSM engine: Alertmanager webhook → deduplicated ITIL incidents
  (P1 15m / P2 60m / P3 240m / P4 480m), auto-resolution, Boto3 AWS auditor,
  SQLite→S3 DR backup/restore drill.
- GitHub Actions DevSecOps gate: `terraform fmt/validate`, Trivy, `promtool`,
  `amtool`, `pytest`, Docker build.
