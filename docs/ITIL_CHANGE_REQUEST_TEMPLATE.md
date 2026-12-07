# ITIL Request for Change (RFC) — Hybrid Cloud Infrastructure

| Field | Details |
| :--- | :--- |
| **Change Reference** | `CHG-YYYY-NNNN` |
| **Change Type** | Standard / Normal / Emergency |
| **Service Impacted** | UniBridge Hybrid Campus & AWS Infrastructure (`eu-west-2`) |
| **Implementation Owner** | Infrastructure DevOps Engineer (ITS Cloud & Campus Infrastructure) |
| **Change Window** | Outside peak teaching hours (e.g., Sunday 02:00–04:00 GMT) |

## 1. Business Justification & Scope
*Summary of operational, security, or FinOps improvement and linked Problem/Incident ticket.*

## 2. Pre-Implementation Checks
- [ ] Infrastructure changes authored in Terraform (`terraform/`) and formatted (`terraform fmt`).
- [ ] GitHub Actions CI/CD pipeline passed (`terraform validate`, Trivy IaC scan, `promtool`, `pytest`).
- [ ] Fresh DR backup verified via `dr_backup.py` (`dr_drill_status: PASSED`).
- [ ] Peer review completed by a Cloud & Campus Infrastructure colleague.

## 3. Implementation Plan
1. Merge approved Pull Request into `main`.
2. Execute `terraform plan -out=tfplan` and verify zero unintended resource destructions.
3. Apply change (`terraform apply tfplan`) or deploy updated containers via SSM.

## 4. Verification & Post-Implementation Testing
- Confirm Grafana SLA Overview reports `UP (SLA OK)` and 2 healthy nodes.
- Confirm `POST /api/v1/audit/run` returns 100% compliance score with 0 high-severity findings.

## 5. Backout / Rollback Plan
1. Revert the Git commit (`git revert <sha>`) and re-run `terraform apply` to restore prior state.
2. If persistent data was modified, restore the latest verified AES-256 snapshot from `s3://<infra-logs-bucket>/dr-backups/`.