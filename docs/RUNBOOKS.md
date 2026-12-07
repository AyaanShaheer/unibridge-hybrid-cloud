# UniBridge 3rd-Line Incident Response Runbooks

All alerts routed from Prometheus Alertmanager to the ITSM API include a `runbook_id` linking directly to the operational procedures below.

| Runbook ID | Alert Name | Priority | Target SLA | Service |
| :--- | :--- | :---: | :---: | :--- |
| **RB-001** | `CampusPortalCompleteOutage` | P1 | 15 mins | `campus-portal` |
| **RB-002** | `CampusNodeDegraded` | P2 | 60 mins | `campus-portal` |
| **RB-003** | `HighEdgeLatency` | P3 | 240 mins | `campus-portal` |
| **RB-004** | `HighGatewayCPU` / `HighGatewayMemory` | P2 / P3 | 60 / 240 mins | `aws-cloud-gateway` |
| **RB-005** | AWS Security Drift / FinOps Finding | P3 | 240 mins | `aws-governance` |

---

## RB-001: Campus Portal Complete Outage (P1 Critical)
**Impact:** Staff and students cannot reach the portal via the Edge Load Balancer.
1. Connect via AWS SSM Session Manager (`aws ssm start-session --target <instance-id> --region eu-west-2`).
2. Check Edge LB and backend pool status: `docker compose ps` and `docker logs --tail 50 edge-lb`.
3. Validate NGINX upstream syntax: `docker exec edge-lb nginx -t`.
4. Verify AWS Security Group and NACL changes in Terraform state (`terraform plan`) to rule out unauthorized firewall changes.
5. Restart failed services (`docker compose up -d`), confirm `curl -I http://localhost/healthz` returns `200 OK`, and verify incident auto-resolution in ITSM API.

## RB-002: Redundant Campus Node Degraded (P2 High)
**Impact:** Service remains live via failover, but high-availability redundancy is lost.
1. Inspect the affected container: `docker ps -a` and `docker logs --tail 100 <campus-node-x>`.
2. Check host disk and memory headroom (`df -h && free -h`) to rule out OOM termination.
3. Restore the node (`docker start <campus-node-x>`) and confirm Grafana **Healthy Backend Campus Nodes** returns to `2`.
4. Confirm Alertmanager sends the resolved webhook and transitions the ITSM ticket to `Resolved`.

## RB-003: High Edge Latency > 500ms (P3 Warning)
**Impact:** Degraded user experience across campus/hybrid web services.
1. Review Grafana **Synthetic Probe Latency** and **AWS Gateway Network I/O** panels to isolate whether delay is at the edge proxy or a specific backend node.
2. Check upstream response times in NGINX logs (`docker logs --tail 100 edge-lb`).
3. Verify host CPU steal/throttling (`top -b -n 1`) on `t3.micro` burstable credits.

## RB-004: AWS Cloud Gateway CPU / Memory Exhaustion (P2 / P3)
**Impact:** Risk of monitoring blind spots or edge proxy instability.
1. Identify top consumers: `docker stats --no-stream` and `free -h`.
2. Check Prometheus TSDB retention (`--storage.tsdb.retention.time=7d`) and swap utilization.
3. If sustained CPU/RAM exceeds 80% during normal academic peak hours, submit an ITIL Change Request to right-size the EC2 instance type in `terraform/variables.tf`.

## RB-005: AWS Security Drift or FinOps Waste Detected (P3 Warning)
**Impact:** Non-compliance with university security posture or avoidable AWS cloud spend.
1. Retrieve the latest audit payload via `POST /api/v1/audit/run`.
2. Never remediate manually in the AWS Console—update the authoritative Terraform configuration (`terraform/`) to eliminate configuration drift.
3. Run `terraform plan`, submit via PR to pass the GitHub Actions Trivy security gate, and apply post-approval.