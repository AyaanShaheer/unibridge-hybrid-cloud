# Security Policy

## Reporting a vulnerability

This is a personal portfolio/reference project, not a production service
holding user data. If you spot a security issue, please open a GitHub issue
(or contact the maintainer privately via the GitHub profile) — do not post
working exploit details against any live deployment.

## Security model (by design)

- **No SSH**: port 22 is closed everywhere; administration is via AWS SSM
  Session Manager only (`aws ssm start-session --target <id>`).
- **Zero static AWS keys**: the gateway EC2 instance uses a least-privilege
  IAM role (read-only audit actions + DR-backup prefix on one S3 bucket).
- **IMDSv2 enforced** (`http_tokens = "required"`) on the gateway instance.
- **Network scoping**: security-group ingress is pinned to a single admin
  `/32` (`my_ip_cidr`, validated in Terraform) — never `0.0.0.0/0`.
- **S3**: Block Public Access (all 4 flags), AES-256 default encryption,
  versioning, and lifecycle tiering (Standard → Standard-IA → Glacier).
- **Secrets**: Grafana admin password and Terraform variables come from
  git-ignored `.env` / `*.tfvars` files. Nothing secret is committed.
- **Continuous drift detection**: `POST /api/v1/audit/run` checks SG exposure
  (IPv4 + IPv6), IMDSv2, EBS encryption/idle volumes, S3 controls and tags.

## Known limitations (honest list)

- The ITSM API has no authentication — it is designed to sit behind the
  edge proxy / `/32` security group, not on the public internet.
- SQLite is deliberate for this scale; the DR script provides backup/restore
  to S3, but a multi-writer deployment would move to PostgreSQL/RDS.
- VPC Flow Logs land in S3 for audit; alerting on them is future work
  (see Roadmap in README).
