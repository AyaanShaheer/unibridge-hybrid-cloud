"""Offline test for the S3 DR backup / restore verification drill."""

import os
import sqlite3

from dr_backup import run_dr_backup_and_verify


class FakeS3:
    """Minimal in-memory S3 stand-in: put_object + download_file."""

    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ServerSideEncryption=None):
        self.objects[(Bucket, Key)] = Body.read()
        self.encryption = ServerSideEncryption

    def download_file(self, bucket, key, filename):
        with open(filename, "wb") as fh:
            fh.write(self.objects[(bucket, key)])


def _seed_db(path):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE incidents (id INTEGER PRIMARY KEY, number TEXT, state TEXT)"
    )
    conn.executemany(
        "INSERT INTO incidents VALUES (?, ?, ?)",
        [(1, "INC0001001", "New"), (2, "INC0001002", "Resolved")],
    )
    conn.commit()
    conn.close()


def test_dr_drill_backup_restore_and_verify(tmp_path):
    db_path = str(tmp_path / "incidents.db")
    _seed_db(db_path)
    fake_s3 = FakeS3()

    result = run_dr_backup_and_verify(
        db_path, "unibridge-test-bucket", "eu-west-2", s3_client=fake_s3
    )

    assert result["dr_drill_status"] == "PASSED"
    assert result["encryption"] == "AES256"
    assert result["sha256_checksum_match"] is True
    assert result["sqlite_integrity_check"] == "ok"
    assert result["restored_incident_records"] == 2
    assert result["s3_destination"].startswith("s3://unibridge-test-bucket/dr-backups/")
    assert os.path.basename(result["s3_destination"]).endswith(".db.gz")
