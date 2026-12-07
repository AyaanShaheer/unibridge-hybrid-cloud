"""Offline unit tests for the AWS security-drift / FinOps auditor.

Uses hand-written fake Boto3 clients — no AWS account, credentials or
network needed (``pip install -r requirements.txt pytest`` then ``pytest``).
"""

from aws_auditor import exposed_sensitive_ports, run_aws_audit
from botocore.exceptions import ClientError


def _sg(sg_id, name, perms):
    return {"GroupId": sg_id, "GroupName": name, "IpPermissions": perms}


class FakeEC2:
    def describe_security_groups(self):
        return {"SecurityGroups": [
            # SSH wide open on IPv4 — must be flagged
            _sg("sg-open", "wide-open", [
                {"FromPort": 22, "ToPort": 22, "IpProtocol": "tcp",
                 "IpRanges": [{"CidrIp": "0.0.0.0/0"}]},
            ]),
            # RDP wide open on IPv6 — must be flagged (IPv6 was previously missed)
            _sg("sg-v6", "v6-open", [
                {"FromPort": 3389, "ToPort": 3389, "IpProtocol": "tcp",
                 "IpRanges": [], "Ipv6Ranges": [{"CidrIpv6": "::/0"}]},
            ]),
            # All-traffic rule (no ports) scoped to campus CIDR — compliant
            _sg("sg-ok", "campus-only", [
                {"IpProtocol": "-1",
                 "IpRanges": [{"CidrIp": "203.0.113.10/32"}]},
            ]),
        ]}

    def describe_instances(self):
        return {"Reservations": [{"Instances": [
            {"InstanceId": "i-compliant", "State": {"Name": "running"},
             "MetadataOptions": {"HttpTokens": "required"},
             "Tags": [{"Key": "Department"}, {"Key": "Project"}]},
            {"InstanceId": "i-drifted", "State": {"Name": "running"},
             "MetadataOptions": {"HttpTokens": "optional"},
             "Tags": [{"Key": "Department"}]},
            {"InstanceId": "i-terminated", "State": {"Name": "terminated"},
             "MetadataOptions": {"HttpTokens": "optional"}, "Tags": []},
        ]}]}

    def describe_volumes(self):
        return {"Volumes": [
            {"VolumeId": "vol-ok", "Encrypted": True, "State": "in-use",
             "Size": 20, "VolumeType": "gp3"},
            {"VolumeId": "vol-idle-plain", "Encrypted": False, "State": "available",
             "Size": 50, "VolumeType": "gp2"},
        ]}


class FakeS3:
    def list_buckets(self):
        return {"Buckets": [{"Name": "unibridge-infra-logs-123456789012"},
                            {"Name": "someone-elses-bucket"}]}

    def get_public_access_block(self, Bucket):
        if Bucket.startswith("unibridge-"):
            return {"PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True, "BlockPublicPolicy": True,
                "IgnorePublicAcls": True, "RestrictPublicBuckets": True}}
        raise ClientError({"Error": {"Code": "NoSuchPublicAccessBlockConfiguration"}},
                          "GetPublicAccessBlock")

    def get_bucket_encryption(self, Bucket):
        return {"ServerSideEncryptionConfiguration": {"Rules": []}}

    def get_bucket_lifecycle_configuration(self, Bucket):
        raise ClientError({"Error": {"Code": "NoSuchLifecycleConfiguration"}},
                          "GetBucketLifecycleConfiguration")


def test_exposed_sensitive_ports_ipv4_ipv6_and_all_traffic():
    assert exposed_sensitive_ports(_sg("sg-1", "x", [
        {"FromPort": 22, "ToPort": 22, "IpRanges": [{"CidrIp": "0.0.0.0/0"}]},
    ])) == [22]
    assert exposed_sensitive_ports(_sg("sg-2", "x", [
        {"FromPort": 3350, "ToPort": 3400, "IpRanges": [], "Ipv6Ranges": [{"CidrIpv6": "::/0"}]},
    ])) == [3389]
    # protocol "-1" with no port fields = all ports exposed
    assert exposed_sensitive_ports(_sg("sg-3", "x", [
        {"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]},
    ])) == [22, 3306, 3389, 5432]
    # scoped to a single admin IP = compliant
    assert exposed_sensitive_ports(_sg("sg-4", "x", [
        {"FromPort": 22, "ToPort": 22, "IpRanges": [{"CidrIp": "203.0.113.10/32"}]},
    ])) == []


def test_audit_flags_drift_and_waste_and_skips_terminated_instances():
    report = run_aws_audit(region="eu-west-2", ec2_client=FakeEC2(), s3_client=FakeS3())
    issues = {(f["resource"], f["category"]) for f in report["findings"]}

    assert ("sg-open (wide-open)", "Security Drift") in issues
    assert ("sg-v6 (v6-open)", "Security Drift") in issues
    assert ("i-drifted", "Security Drift") in issues        # IMDSv2 not enforced
    assert ("i-drifted", "FinOps Governance") in issues     # missing Project tag
    assert ("vol-idle-plain", "FinOps Waste") in issues     # unattached volume
    assert ("vol-idle-plain", "Security Drift") in issues   # unencrypted
    assert ("unibridge-infra-logs-123456789012", "FinOps Waste") in issues  # no lifecycle

    # Terminated instances and non-UniBridge buckets are out of scope.
    assert not any(f["resource"] == "i-terminated" for f in report["findings"])
    assert not any("someone-elses" in f["resource"] for f in report["findings"])

    # 3 SGs + 2 live instances x 2 checks + 2 volumes x 2 checks + 3 S3 checks = 14
    assert report["checks_total"] == 14
    assert report["checks_passed"] == 14 - 7  # 7 findings above, one per failed check
    assert report["findings_count"] == 7
    assert report["compliance_score_pct"] == 50.0


def test_audit_clean_estate_scores_100():
    class CleanEC2(FakeEC2):
        def describe_security_groups(self):
            return {"SecurityGroups": [_sg("sg-ok", "campus-only", [
                {"FromPort": 443, "ToPort": 443,
                 "IpRanges": [{"CidrIp": "203.0.113.10/32"}]},
            ])]}

        def describe_instances(self):
            return {"Reservations": [{"Instances": [
                {"InstanceId": "i-ok", "State": {"Name": "running"},
                 "MetadataOptions": {"HttpTokens": "required"},
                 "Tags": [{"Key": "Department"}, {"Key": "Project"}]},
            ]}]}

        def describe_volumes(self):
            return {"Volumes": [{"VolumeId": "vol-ok", "Encrypted": True,
                                 "State": "in-use", "Size": 20, "VolumeType": "gp3"}]}

    class CleanS3(FakeS3):
        def get_bucket_lifecycle_configuration(self, Bucket):
            return {"Rules": [{"ID": "tiering", "Status": "Enabled"}]}

    report = run_aws_audit(region="eu-west-2", ec2_client=CleanEC2(), s3_client=CleanS3())
    assert report["findings"] == []
    assert report["compliance_score_pct"] == 100.0
