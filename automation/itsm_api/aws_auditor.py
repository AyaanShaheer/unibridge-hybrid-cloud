import os
from datetime import datetime, timezone
from typing import Any, Dict, List
import boto3
from botocore.exceptions import ClientError

SENSITIVE_PORTS = {22: "SSH", 3389: "RDP", 3306: "MySQL", 5432: "PostgreSQL"}
REQUIRED_TAGS = {"Department", "Project"}


def run_aws_audit(region: str | None = None) -> Dict[str, Any]:
    """Audits AWS EC2, EBS, Security Groups, and S3 for security drift and FinOps waste."""
    target_region = region or os.getenv("AWS_DEFAULT_REGION", "eu-west-2")
    ec2 = boto3.client("ec2", region_name=target_region)
    s3 = boto3.client("s3", region_name=target_region)

    findings: List[Dict[str, Any]] = []
    checks_passed = 0
    checks_total = 0

    # 1. Security Groups: Check for 0.0.0.0/0 exposure on sensitive management/DB ports
    sgs = ec2.describe_security_groups().get("SecurityGroups", [])
    for sg in sgs:
        sg_id = sg["GroupId"]
        sg_name = sg.get("GroupName", "unknown")
        exposed = False
        for perm in sg.get("IpPermissions", []):
            from_p = perm.get("FromPort")
            to_p = perm.get("ToPort")
            ip_ranges = [r.get("CidrIp") for r in perm.get("IpRanges", [])]
            if "0.0.0.0/0" not in ip_ranges:
                continue
            for port, label in SENSITIVE_PORTS.items():
                if from_p is None or (from_p <= port <= to_p):
                    exposed = True
                    findings.append({
                        "category": "Security Drift",
                        "severity": "HIGH",
                        "resource": f"{sg_id} ({sg_name})",
                        "issue": f"Port {port} ({label}) is open to 0.0.0.0/0",
                        "recommendation": "Restrict ingress to campus CIDR or use AWS SSM Session Manager."
                    })
        checks_total += 1
        if not exposed:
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
        if not b_name.startswith("unibridge-"):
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
        "audited_at": datetime.now(timezone.utc).isoformat(),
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