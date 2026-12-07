# UniBridge — Hybrid Cloud & ITSM Observability Platform

![CI/CD Pipeline](https://github.com/AyaanShaheer/unibridge-hybrid-cloud/actions/workflows/ci-cd.yml/badge.svg)
![AWS Region](https://img.shields.io/badge/AWS-eu--west--2%20(London)-FF9900?logo=amazonaws&logoColor=white)
![Terraform](https://img.shields.io/badge/IaC-Terraform-7B42BC?logo=terraform&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI%20%7C%20Boto3-009688?logo=fastapi&logoColor=white)
![Tests](https://img.shields.io/badge/tests-10%20passed-brightgreen)
![Coverage](https://img.shields.io/badge/coverage-87%25-brightgreen)
![License](https://img.shields.io/badge/license-MIT-blue)

**A production-aligned reference implementation of a UK university hybrid-cloud estate** — Terraform-provisioned AWS foundation (London, `eu-west-2`), a containerised HA edge + observability stack (NGINX · Prometheus · Grafana · Alertmanager), and a FastAPI ITSM engine that turns alerts into deduplicated, SLA-tracked ITIL incidents and audits the cloud for security drift and FinOps waste.

It exists to solve four real operational problems in a multi-campus Higher Education estate:

| Problem | What UniBridge does about it |
| :--- | :--- |
| **Network & security drift** (console-clicked changes nobody reviews) | Everything is Terraform; a Boto3 auditor continuously checks SG exposure (IPv4 + IPv6), IMDSv2, EBS encryption and S3 controls, and can auto-open tickets for findings. |
| **Reactive incident firefighting** | Prometheus alerts flow Alertmanager → webhook → auto-created, deduplicated incidents with P1–P4 SLA timers (15m / 60m / 240m / 480m), runbook links, and auto-resolution on recovery. |
| **Ungoverned cloud spend** | $5/mo AWS Budgets guardrail with forecast alerts, mandatory cost-allocation tags (audited), S3 lifecycle tiering to Standard-IA/Glacier, and idle-EBS detection (all free-tier friendly). |
| **Slow, manual disaster recovery** | One-command drill: online SQLite backup → gzip → AES-256 S3 → restore → SHA-256 + `PRAGMA integrity_check` verification, in ~1s. |

---

## Highlights (verified, not aspirational)

| Domain | Implementation | Verified outcome |
| :--- | :--- | :--- |
| **Hybrid cloud IaC** | 24 Terraform resource blocks (~28 resources with `count`) in `eu-west-2`: Multi-AZ public/private subnets, route tables, stateless NACL, free S3 Gateway Endpoint, VPC Flow Logs → S3, IMDSv2-enforced EC2 | **Zero SSH anywhere** — admin access exclusively via AWS SSM Session Manager; SG ingress pinned to one admin `/32` (Terraform-validated) |
| **HA edge & observability** | Docker Compose: NGINX HA load balancer (2 campus nodes, `proxy_next_upstream` failover), Prometheus (15s scrape), Blackbox + Node Exporters, Alertmanager, Grafana-as-Code (provisioned datasource + 6-panel SLA dashboard) | Synthetic probing every 15s; node failure = **P2 incident auto-created, auto-resolved ~60s after recovery**; complete outage = P1 |
| **ITIL / ServiceNow automation** | FastAPI service: Alertmanager webhook receiver with fingerprint deduplication, priority normalisation, SLA due/breach computation, MTTR stats, Prometheus `/metrics` | Full lifecycle covered by tests: firing → created → deduplicated → auto-resolved (see `test_main.py`) |
| **Security & FinOps auditing** | Boto3 engine on the EC2 IAM role (zero static keys, read-only policy): SG `0.0.0.0/0`/`::/0` sensitive ports, IMDSv2, required tags, EBS encryption + idle volumes, S3 Public Access Block / encryption / lifecycle | Scored compliance report (% + per-check findings); recorded live run: **100% (10/10)** against the deployed estate — screenshot below |
| **DR & DevSecOps** | GitHub Actions gate: `terraform fmt/validate`, Trivy IaC scan, `promtool`/`amtool`, dashboard JSON + Compose validation, Ruff, `pytest` with coverage, Docker build | **10 tests pass, 87% coverage** (offline fakes — no AWS needed); DR drill **PASSED** (AES-256, SHA-256 match, integrity `ok`) |

---

## Architecture

```mermaid
flowchart LR
    User["Campus / Admin Traffic<br/>(SG allowlist: single /32)"] --> Edge["Edge Reverse Proxy<br/>(NGINX HA Load Balancer)"]
    subgraph AWS["AWS VPC · 10.20.0.0/16 · eu-west-2"]
        Edge --> N1["Campus Node 1<br/>(Headington Primary)"]
        Edge --> N2["Campus Node 2<br/>(Headington Secondary)"]
        BB["Blackbox & Node Exporters"] --> Prom["Prometheus<br/>(SLA & capacity rules)"]
        Prom --> Graf["Grafana<br/>(provisioned SLA dashboard)"]
        Prom --> AM["Alertmanager<br/>(P1–P3 routing)"]
        AM -->|Webhook| API["FastAPI ITSM & Audit Engine<br/>(SQLite · Boto3 via IAM role)"]
        API -->|Read-only audit| RES["AWS EC2 · SG · EBS · S3 APIs"]
        API -->|AES-256 DR backup| S3["Encrypted S3<br/>(Flow Logs + lifecycle tiering)"]
        VPC["Private subnets + NACL<br/>+ S3 Gateway Endpoint"] -.-> S3
    end
    Admin["3rd-Line Engineer"] -->|Zero-SSH SSM Session Manager| AWS
```

**Request/incident flow:** synthetic probe fails → Prometheus alert (`for: 30s`) → Alertmanager groups by alertname/priority/service → webhook to the ITSM API → incident created (or deduplicated by fingerprint) with the right SLA target and runbook (`RB-001`…`RB-005`) → on recovery Alertmanager sends `resolved` → incident auto-resolves and MTTR/stats update.

---

## Quick Start

### Option A — Run the ITSM API + tests locally (no AWS, no Docker) · ~2 min

```bash
make test        # creates .venv, installs dev deps, runs 10 tests with coverage
make lint        # Ruff
make api-run     # http://localhost:8000/docs (Swagger UI) · /health · /ready · /metrics
```

Try it end-to-end by hand:

```bash
# Fire a synthetic P2 alert (same payload Alertmanager sends)
curl -X POST http://localhost:8000/api/v1/webhooks/alertmanager -H 'Content-Type: application/json' -d '{
  "status": "firing",
  "alerts": [{"status": "firing", "fingerprint": "demo-001",
    "labels": {"alertname": "CampusNodeDegraded", "priority": "P2", "service": "campus-portal", "runbook": "RB-002"},
    "annotations": {"summary": "P2 HIGH: campus node down"}}]}'

curl http://localhost:8000/api/v1/incidents        # deduplicated, SLA-tracked tickets
curl http://localhost:8000/api/v1/stats            # counts, SLA breaches, MTTR
curl http://localhost:8000/metrics                 # Prometheus exposition
```

### Option B — Full observability stack locally (Docker required)

```bash
cp monitoring/.env.example monitoring/.env   # set GRAFANA_ADMIN_PASSWORD
make stack-up                                # edge-lb :80 · Grafana :3000 · ITSM API :8000
docker compose -f monitoring/docker-compose.yml ps
```

### Option C — Deploy the AWS foundation (your own account, `eu-west-2`)

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # set my_ip_cidr = "<your-ip>/32" and alert_email
terraform init && terraform apply              # ~24 resource blocks; free-tier sized (t3.micro)
terraform output ssm_connect_command           # zero-SSH admin access
# Then, via SSM on the gateway: clone repo, `cp monitoring/.env.example monitoring/.env`, `docker compose up -d --build`
curl -X POST http://<gateway>:8000/api/v1/audit/run   # live security & FinOps audit
docker exec itsm-api python /app/dr_backup.py --bucket <logs_bucket_from_output>   # DR drill
```

> 💰 **Cost guardrail:** a `$5/month` AWS Budgets alert (80% forecasted) is built in (`terraform/finops.tf`); the estate is sized for AWS Free Tier. Run `terraform destroy` when done.

---

## API Reference

Base URL: `http://localhost:8000` · Interactive docs: `/docs`

| Method & path | Purpose |
| :--- | :--- |
| `GET /health` | Liveness probe |
| `GET /ready` | Readiness probe (verifies the SQLite incident store) |
| `GET /metrics` | Prometheus text exposition (`unibridge_incidents_total`, `unibridge_sla_breaches_total`, …) |
| `POST /api/v1/webhooks/alertmanager` | Alertmanager webhook → create / deduplicate / auto-resolve ITIL incidents |
| `GET /api/v1/incidents?state=&priority=&limit=&offset=` | List incidents (validated filters, pagination, computed `sla_due_at` / `sla_breached` / `elapsed_mins`) |
| `GET /api/v1/incidents/{number}` | Fetch one incident (`404` if unknown) |
| `GET /api/v1/stats` | Operational summary: open/resolved counts, by priority, SLA breaches, MTTR |
| `POST /api/v1/audit/run?create_tickets=true` | Run the live AWS audit (EC2/SG/EBS/S3); optionally auto-open P3 tickets per finding |

**SLA targets:** P1 = 15m · P2 = 60m · P3 = 240m · P4 = 480m. Unknown priority labels from alerts are normalised to P3.

---

## Repository Structure

```text
├── .github/workflows/ci-cd.yml     # DevSecOps gate: Terraform + Trivy, promtool/amtool, Ruff, pytest+coverage, Docker build
├── terraform/                      # AWS eu-west-2 foundation: VPC, SG/NACL, IAM least-privilege, S3 FinOps, EC2 gateway, budget guardrail
├── monitoring/                     # Docker Compose stack: HA edge LB, Prometheus rules, Alertmanager routing, Grafana-as-Code
├── automation/itsm_api/            # FastAPI ITSM engine (main.py), Boto3 auditor (aws_auditor.py), DR drill (dr_backup.py) + tests
├── docs/                           # RB-001…RB-005 runbooks, ITIL change template, verification screenshots
├── Makefile · pyproject.toml       # `make test|lint|stack-up|api-run`, Ruff/pytest/coverage config
└── CONTRIBUTING.md · SECURITY.md · CHANGELOG.md
```

## Testing & CI

```bash
make test          # 10 offline tests (fake Boto3 clients + temp SQLite) · 87% coverage, ≥80% gate
make lint          # Ruff (E/F/I/UP/B/BLE ruleset, py312)
make fmt-check && make tf-validate
```

The GitHub Actions pipeline additionally runs Trivy, `promtool`/`amtool` config validation, dashboard JSON + Compose validation, and a container build on every push/PR to `main`. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Security Model (summary)

No SSH (SSM only) · no static AWS keys (least-privilege IAM role) · IMDSv2 enforced · SG ingress pinned to a single admin `/32` · S3 Block Public Access + AES-256 + versioning · secrets only via git-ignored `.env`/`*.tfvars` · continuous drift auditing. Full details and honest limitations: [SECURITY.md](SECURITY.md).

## Evidence

![Grafana SLA Overview — edge status, healthy nodes, gateway CPU/memory](docs/screenshots/grafana-sla.png)
![Live AWS compliance audit output](docs/screenshots/aws-audit.png)

*Recorded from the live `eu-west-2` deployment: Grafana SLA dashboard (provisioned as code) and the ITSM auditor's compliance report.*

## Documentation

- [Incident Response Runbooks RB-001 → RB-005](docs/RUNBOOKS.md)
- [ITIL Standard Change Request Template](docs/ITIL_CHANGE_REQUEST_TEMPLATE.md)
- [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Changelog](CHANGELOG.md)

---

## 📄 CV / LinkedIn — copy-paste bullets

**Project title:** *UniBridge — Hybrid Cloud & ITSM Observability Platform (AWS · Terraform · Prometheus/Grafana · FastAPI)*

**One-liner:**
> Built and deployed a university hybrid-cloud reference platform on AWS (`eu-west-2`) with Terraform IaC, containerised HA/observability (NGINX, Prometheus, Grafana, Alertmanager), and a FastAPI ITSM engine automating incident creation, SLA tracking and cloud security/FinOps auditing.

**CV bullets (pick 4–5, tailor to the role):**

- Designed and deployed a **Multi-AZ AWS VPC** (public/private subnets, NACLs, security groups, S3 Gateway Endpoint, VPC Flow Logs) as **24 Terraform resource blocks** in `eu-west-2`, with **zero SSH exposure** — administration exclusively via **SSM Session Manager** under a least-privilege IAM role (IMDSv2 enforced, no static credentials).
- Built a **containerised observability stack** (Docker Compose: NGINX HA load balancer with upstream failover, Prometheus, Blackbox/Node Exporter, Alertmanager, Grafana-as-Code) providing **15-second synthetic probing** and a provisioned 6-panel SLA dashboard; verified automatic incident creation on node failure and **auto-resolution within ~60s** of recovery.
- Engineered a **FastAPI ITSM automation service** receiving Alertmanager webhooks: fingerprint **deduplication**, **P1–P4 SLA timers** (15m/60m/240m/480m) with breach reporting, MTTR analytics, runbook linking (RB-001…RB-005), and a Prometheus `/metrics` endpoint — backed by **SQLite with a verified online backup/restore drill** to AES-256-encrypted S3 (SHA-256 checked, `PRAGMA integrity_check`, ~1s).
- Implemented a **Boto3 cloud-governance auditor** checking security-group exposure (IPv4/IPv6), IMDSv2, EBS encryption/idle waste, S3 public-access/encryption/lifecycle and cost-allocation tagging, scoring estate compliance (recorded live run: **100%**) and auto-opening ITIL tickets from findings — plus a **$5/month AWS Budgets FinOps guardrail**.
- Built a **GitHub Actions DevSecOps pipeline** gating every change: `terraform fmt/validate`, **Trivy** IaC scanning, `promtool`/`amtool` config checks, **Ruff** lint, **pytest with 87% coverage** (10 offline tests using fake Boto3 clients), and Docker image builds.

**Skills line:**
`AWS (VPC · EC2 · IAM · S3 · SSM · Budgets) · Terraform · Docker Compose · Prometheus · Grafana · Alertmanager · FastAPI · Python · Boto3 · GitHub Actions CI/CD · Trivy · ITIL/ServiceNow concepts · Linux/Nginx`

**Relevant target roles:** Cloud Engineer · DevOps Engineer · Platform Engineer · Site Reliability Engineer (SRE) · IT Infrastructure Engineer · Cloud Support Engineer (3rd line).

*Tip: link this repo on your CV/LinkedIn Featured section and keep the CI badge green — recruiters and hiring managers do click through.*

---

## Roadmap (honest next steps)

- AuthN/Z on the ITSM API (the gateway currently relies on the `/32` SG + SSM perimeter) and OIDC for Grafana
- PostgreSQL/RDS instead of SQLite for multi-writer scale; Terraform remote backend (S3 + DynamoDB locking)
- ALB + Auto Scaling instead of the single gateway EC2; Flow-Log anomaly alerting
- IaC test coverage (`terraform test` / Checkov) and container image signing (cosign)

## License

MIT — see [LICENSE](LICENSE).
