import os
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import ClientError

SENSITIVE_PORTS = {22: "SSH", 3389: "RDP", 3306: "MySQL", 5432: "PostgreSQL"}
REQUIRED_TAGS = {"Department", "Project"}
OPEN_TO_WORLD = {"0.0.0.0/0", "::/0"}


def exposed_sensitive_ports(sg: dict[str, Any]) -> list[int]:
    """Sensitive ports reachable from 0.0.0.0/0 or ::/0 in one security group.

    Pure function (no AWS calls) so the rule can be unit-tested directly.
    A missing FromPort/ToPort (e.g. protocol "-1", all traffic) is treated
    as the full 0-65535 range.
    """
    exposed: list[int] = []
    for perm in sg.get("IpPermissions", []):
        cidrs = {r.get("CidrIp") for r in perm.get("IpRanges", [])}
        cidrs |= {r.get("CidrIpv6") for r in perm.get("Ipv6Ranges", [])}
        if not (cidrs & OPEN_TO_WORLD):
            continue
        from_p = perm.get("FromPort") or 0
        to_p = perm.get("ToPort")
        if to_p is None:
            to_p = 65535
        for port in SENSITIVE_PORTS:
            if from_p <= port <= to_p and port not in exposed:
                exposed.append(port)
    return sorted(exposed)


def run_aws_audit(
    region: str | None = None,
    ec2_client: Any = None,
    s3_client: Any = None,
) -> dict[str, Any]:
    """Audits AWS EC2, EBS, Security Groups, and S3 for security drift and FinOps waste.

    Clients are injectable so the whole audit can be unit-tested offline
    with fakes; by default real Boto3 clients are created (using the EC2
    IAM role / instance metadata on the gateway host).
    """
    target_region = region or os.getenv("AWS_DEFAULT_REGION", "eu-west-2")
    ec2 = ec2_client or boto3.client("ec2", region_name=target_region)
    s3 = s3_client or boto3.client("s3", region_name=target_region)
    bucket_prefix = os.getenv("AUDIT_S3_PREFIX", "unibridge-")

    findings: list[dict[str, Any]] = []
    checks_passed = 0
    checks_total = 0

    # 1. Security Groups: sensitive ports open to 0.0.0.0/0 or ::/0 (IPv4 + IPv6)
    sgs = ec2.describe_security_groups().get("SecurityGroups", [])
    for sg in sgs:
        sg_id = sg["GroupId"]
        sg_name = sg.get("GroupName", "unknown")
        exposed_ports = exposed_sensitive_ports(sg)
        for port in exposed_ports:
            findings.append({
                "category": "Security Drift",
                "severity": "HIGH",
                "resource": f"{sg_id} ({sg_name})",
                "issue": f"Port {port} ({SENSITIVE_PORTS[port]}) is open to the internet (0.0.0.0/0 or ::/0)",
                "recommendation": "Restrict ingress to campus CIDR or use AWS SSM Session Manager."
            })
        checks_total += 1
        if not exposed_ports:
            checks_passed += 1

    # 2. EC2 Instances: Check IMDSv2 enforcement & FinOps cost-allocation tags
    reservations = ec2.describe_instances().get("Reservations", [])
    for res in reservations:
        for inst in res.get("Instances", []):
            if inst.get("State", {}).get("Name") == "terminated":
                continue
            inst_id = inst["InstanceId"]

            # IMDSv2 check
            checks_total += 1
            tokens = inst.get("MetadataOptions", {}).get("HttpTokens")
            if tokens != "required":
                findings.append({
                    "category": "Security Drift",
                    "severity": "HIGH",
                    "resource": inst_id,
                    "issue": "IMDSv2 is not enforced (HttpTokens != required)",
                    "recommendation": "Enforce IMDSv2 via Terraform metadata_options."
                })
            else:
                checks_passed += 1

            # FinOps cost tagging check
            checks_total += 1
            existing_tags = {t["Key"] for t in inst.get("Tags", [])}
            missing = sorted(REQUIRED_TAGS - existing_tags)
            if missing:
                findings.append({
                    "category": "FinOps Governance",
                    "severity": "LOW",
                    "resource": inst_id,
                    "issue": f"Missing required cost-allocation tags: {', '.join(missing)}",
                    "recommendation": "Apply Terraform default_tags for faculty/department chargeback."
                })
            else:
                checks_passed += 1

    # 3. EBS Volumes: Check encryption and unattached (idle) storage waste
    volumes = ec2.describe_volumes().get("Volumes", [])
    for vol in volumes:
        vol_id = vol["VolumeId"]
        checks_total += 2

        if not vol.get("Encrypted", False):
            findings.append({
                "category": "Security Drift",
                "severity": "MEDIUM",
                "resource": vol_id,
                "issue": "EBS volume is not encrypted at rest",
                "recommendation": "Enable default EBS encryption in eu-west-2."
            })
        else:
            checks_passed += 1

        if vol.get("State") == "available":
            findings.append({
                "category": "FinOps Waste",
                "severity": "MEDIUM",
                "resource": vol_id,
                "issue": f"Unattached EBS volume ({vol.get('Size')} GiB {vol.get('VolumeType')}) incurring idle spend",
                "recommendation": "Snapshot and delete unattached volumes."
            })
        else:
            checks_passed += 1

    # 4. S3 Buckets: Check Public Access Block, Encryption, and FinOps Lifecycle Tiering
    buckets = s3.list_buckets().get("Buckets", [])
    for b in buckets:
        b_name = b["Name"]
        if bucket_prefix and not b_name.startswith(bucket_prefix):
            continue

        # Public Access Block
        checks_total += 1
        try:
            pab = s3.get_public_access_block(Bucket=b_name)["PublicAccessBlockConfiguration"]
            if all(pab.values()):
                checks_passed += 1
            else:
                findings.append({
                    "category": "Security Drift",
                    "severity": "HIGH",
                    "resource": b_name,
                    "issue": "S3 Block Public Access is partially disabled",
                    "recommendation": "Enable all four S3 Public Access Block flags."
                })
        except ClientError as e:
            findings.append({
                "category": "Security Drift",
                "severity": "HIGH",
                "resource": b_name,
                "issue": f"Public Access Block check failed: {e.response['Error']['Code']}",
                "recommendation": "Configure aws_s3_bucket_public_access_block."
            })

        # Default Encryption
        checks_total += 1
        try:
            s3.get_bucket_encryption(Bucket=b_name)
            checks_passed += 1
        except ClientError as e:
            findings.append({
                "category": "Security Drift",
                "severity": "MEDIUM",
                "resource": b_name,
                "issue": f"Bucket encryption check failed: {e.response['Error']['Code']}",
                "recommendation": "Enable AES256 or KMS default encryption."
            })

        # FinOps Lifecycle Policy
        checks_total += 1
        try:
            lc = s3.get_bucket_lifecycle_configuration(Bucket=b_name)
            if lc.get("Rules"):
                checks_passed += 1
            else:
                raise ValueError("Empty lifecycle rules")
        except (ClientError, ValueError):
            findings.append({
                "category": "FinOps Waste",
                "severity": "LOW",
                "resource": b_name,
                "issue": "No S3 storage lifecycle tiering policy configured",
                "recommendation": "Transition logs to Standard-IA/Glacier and set expiration."
            })

    score = round((checks_passed / checks_total) * 100, 1) if checks_total else 100.0
    return {
        "audited_at": datetime.now(UTC).isoformat(),
        "region": target_region,
        "compliance_score_pct": score,
        "checks_passed": checks_passed,
        "checks_total": checks_total,
        "findings_count": len(findings),
        "findings": findings
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run_aws_audit(), indent=2))