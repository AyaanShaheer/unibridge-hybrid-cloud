# UniBridge Hybrid Cloud & Observability Platform

![CI/CD Pipeline](https://github.com/AyaanShaheer/unibridge-hybrid-cloud/actions/workflows/ci-cd.yml/badge.svg)
![AWS Region](https://img.shields.io/badge/AWS-eu--west--2%20(London)-FF9900?logo=amazonaws&logoColor=white)
![Terraform](https://img.shields.io/badge/IaC-Terraform-7B42BC?logo=terraform&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI%20%7C%20Boto3-009688?logo=fastapi&logoColor=white)

A production-aligned reference implementation solving core operational challenges in a multi-campus Higher Education hybrid cloud estate: **network & security drift**, **reactive incident firefighting**, **AWS FinOps governance**, and **ITIL/ServiceNow automation**.

---

## Architecture Overview

```mermaid
flowchart LR
    User["Campus / Admin Traffic\n(Strict /32 SG Allowlist)"] --> Edge["Edge Reverse Proxy\n(NGINX HA Load Balancer)"]
    subgraph AWS["AWS VPC (10.20.0.0/16 - eu-west-2)"]
        Edge --> N1["Campus Node 1\n(Headington Primary)"]
        Edge --> N2["Campus Node 2\n(Headington Secondary)"]
        BB["Blackbox & Node Exporters"] --> Prom["Prometheus\n(SLA & Capacity Rules)"]
        Prom --> Graf["Grafana\n(Provisioned SLA Dashboard)"]
        Prom --> AM["Alertmanager\n(ITIL P1-P3 Routing)"]
        AM -->|Webhook| API["FastAPI ITSM & Audit Engine\n(SQLite + Boto3 via IAM Role)"]
        API -->|Read-Only Audit| EC2S3["AWS EC2 / SG / EBS / S3 APIs"]
        API -->|AES-256 DR Backup| S3["Encrypted S3 Bucket\n(Flow Logs + Lifecycle Tiering)"]
        VPC["Private Subnets + NACLs\n+ S3 Gateway Endpoint"] -.-> S3
    end
    Admin["3rd-Line Engineer"] -->|Zero-SSH SSM| AWS
```

---

## Key Capabilities & Verified Results

| Domain | Implementation | Verified Metric / Outcome |
| :--- | :--- | :--- |
| **Hybrid Cloud IaC** | Modular Terraform deploying 28 AWS resources in `eu-west-2` (Multi-AZ public/private subnets, stateless NACLs, S3 Gateway Endpoint, VPC Flow Logs, IMDSv2). | **Zero SSH exposure** (Port 22 closed); managed strictly via AWS SSM Session Manager. |
| **High Availability & Observability** | Containerized NGINX HA load balancer, Prometheus, Blackbox/Node Exporters, Alertmanager, and auto-provisioned Grafana dashboards. | Seamless zero-downtime failover across redundant nodes with 15s synthetic probing. |
| **ITIL / ServiceNow Automation** | FastAPI REST service receiving Alertmanager webhooks with alert deduplication, SLA timers (P1: 15m, P2: 60m, P3: 240m), and runbook linking. | Verified `INC0001001` auto-created on node failure and **auto-resolved in 60s** upon recovery. |
| **Security Drift & FinOps Auditing** | Boto3 governance engine authenticating via EC2 IAM Role (zero static keys) checking SG exposure, IMDSv2, EBS encryption/waste, S3 lifecycle tiering, and cost tags. | **100% Compliance Score (10/10 checks passed)** across live AWS estate; AWS Budgets guardrail active. |
| **Disaster Recovery & CI/CD** | Automated online SQLite-to-S3 backup/restore drill (`dr_backup.py`) + GitHub Actions DevSecOps gate (`terraform validate`, Trivy, `promtool`, `amtool`, `pytest`). | DR drill **PASSED** (`AES256`, SHA-256 match, SQLite `PRAGMA integrity_check: ok`) in **0.81s**. |

---

## Repository Structure

```text
├── .github/workflows/ci-cd.yml   # DevSecOps pipeline (Terraform, Trivy, promtool, pytest, Docker)
├── terraform/                    # Modular AWS eu-west-2 VPC, IAM least-privilege, S3 FinOps, EC2
├── monitoring/                   # Docker Compose HA Edge LB, Prometheus, Alertmanager, Grafana-as-Code
├── automation/itsm_api/          # FastAPI ITSM webhook engine, Boto3 AWS auditor, DR script & tests
└── docs/                         # 3rd-line Incident Runbooks (RB-001 to RB-005) & ITIL Change Template
```

---

## Operational Documentation

* [Incident Response Runbooks (RB-001 to RB-005)](docs/RUNBOOKS.md)
* [ITIL Standard Change Request Template](docs/ITIL_CHANGE_REQUEST_TEMPLATE.md)

---

## Quick Start

```bash
# 1. Provision AWS Hybrid Foundation (eu-west-2)
cd terraform
cp terraform.tfvars.example terraform.tfvars   # Add your /32 IP and alert email
terraform init && terraform apply

# 2. Deploy Observability, Edge LB & ITSM Stack on Cloud Gateway (via AWS SSM)
cd monitoring
docker compose up -d --build

# 3. Run Live AWS Security & FinOps Audit
curl -X POST http://localhost:8000/api/v1/audit/run

# 4. Execute Automated S3 Disaster Recovery Drill
docker exec itsm-api python /app/dr_backup.py --bucket <YOUR_INFRA_LOGS_BUCKET>
```

---

## Live Verification Evidence

*(Add your screenshots to `docs/screenshots/` to display them here)*
![Grafana SLA Overview](docs/screenshots/grafana-sla.png)
![Live AWS Compliance Audit](docs/screenshots/aws-audit.png)