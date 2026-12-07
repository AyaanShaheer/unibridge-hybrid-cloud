import argparse
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import time
from datetime import UTC, datetime

import boto3


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_dr_backup_and_verify(db_path: str, bucket: str, region: str, s3_client=None) -> dict:
    """Online SQLite backup -> gzip -> AES-256 S3 upload -> restore & verify.

    ``s3_client`` is injectable for offline unit tests; by default a real
    Boto3 client is created (IAM role on the gateway host).
    """
    start = time.time()
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    s3_key = f"dr-backups/incidents-{timestamp}.db.gz"
    s3 = s3_client or boto3.client("s3", region_name=region)

    with tempfile.TemporaryDirectory() as tmpdir:
        snapshot_path = os.path.join(tmpdir, "snapshot.db")
        gz_path = os.path.join(tmpdir, "snapshot.db.gz")
        downloaded_gz = os.path.join(tmpdir, "restored.db.gz")
        restored_db = os.path.join(tmpdir, "restored.db")

        # 1. Safe online SQLite backup (zero downtime / lock-safe)
        src_conn = sqlite3.connect(db_path)
        dst_conn = sqlite3.connect(snapshot_path)
        with dst_conn:
            src_conn.backup(dst_conn)
        src_conn.close()
        dst_conn.close()

        # 2. Compress and compute SHA-256 checksum
        with open(snapshot_path, "rb") as f_in, gzip.open(gz_path, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
        source_sha256 = sha256_file(gz_path)

        # 3. Upload encrypted backup to S3
        with open(gz_path, "rb") as f:
            s3.put_object(
                Bucket=bucket,
                Key=s3_key,
                Body=f,
                ServerSideEncryption="AES256",
            )

        # 4. Automated Restore Drill: download back & verify checksum
        s3.download_file(bucket, s3_key, downloaded_gz)
        restored_sha256 = sha256_file(downloaded_gz)
        checksum_match = source_sha256 == restored_sha256

        # 5. Decompress & verify SQLite database integrity + row count
        with gzip.open(downloaded_gz, "rb") as f_in, open(restored_db, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)

        verify_conn = sqlite3.connect(restored_db)
        integrity = verify_conn.execute("PRAGMA integrity_check;").fetchone()[0]
        incident_count = verify_conn.execute("SELECT COUNT(*) FROM incidents;").fetchone()[0]
        verify_conn.close()

    elapsed_secs = round(time.time() - start, 2)
    status = "PASSED" if (checksum_match and integrity == "ok") else "FAILED"

    return {
        "dr_drill_status": status,
        "verified_at": datetime.now(UTC).isoformat(),
        "s3_destination": f"s3://{bucket}/{s3_key}",
        "encryption": "AES256",
        "sha256_checksum_match": checksum_match,
        "sqlite_integrity_check": integrity,
        "restored_incident_records": incident_count,
        "rto_verification_seconds": elapsed_secs,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UniBridge DR Backup & Restore Verification")
    parser.add_argument("--db-path", default=os.getenv("DB_PATH", "/data/incidents.db"))
    parser.add_argument("--bucket", required=True, help="Target S3 bucket for encrypted DR backups")
    parser.add_argument("--region", default=os.getenv("AWS_DEFAULT_REGION", "eu-west-2"))
    args = parser.parse_args()

    result = run_dr_backup_and_verify(args.db_path, args.bucket, args.region)
    print(json.dumps(result, indent=2))
    if result["dr_drill_status"] != "PASSED":
        raise SystemExit(1)