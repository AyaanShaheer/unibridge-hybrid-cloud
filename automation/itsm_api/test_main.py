import os
import tempfile
from fastapi.testclient import TestClient

# Point SQLite to an isolated temp database before importing the app
_tmp_dir = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_tmp_dir, "test_incidents.db")

from main import app  # noqa: E402


def test_health_endpoint():
    with TestClient(app) as client:
        res = client.get("/health")
        assert res.status_code == 200
        assert res.json()["status"] == "healthy"


def test_alertmanager_incident_lifecycle():
    firing_payload = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "fingerprint": "test-fp-001",
                "labels": {
                    "alertname": "CampusNodeDegraded",
                    "instance": "http://campus-node-1:80/",
                    "priority": "P2",
                    "service": "campus-portal",
                    "runbook": "RB-002",
                },
                "annotations": {
                    "summary": "P2 HIGH: Redundant campus node down",
                    "description": "Node failed synthetic health check.",
                },
            }
        ],
    }

    resolved_payload = {
        "status": "resolved",
        "alerts": [
            {
                "status": "resolved",
                "fingerprint": "test-fp-001",
                "labels": firing_payload["alerts"][0]["labels"],
                "annotations": firing_payload["alerts"][0]["annotations"],
            }
        ],
    }

    with TestClient(app) as client:
        # 1. Create incident on firing alert
        r1 = client.post("/api/v1/webhooks/alertmanager", json=firing_payload)
        assert r1.status_code == 200
        assert r1.json()["results"][0]["action"] == "created"
        inc_num = r1.json()["results"][0]["number"]

        # 2. Deduplicate repeated firing alert
        r2 = client.post("/api/v1/webhooks/alertmanager", json=firing_payload)
        assert r2.status_code == 200
        assert r2.json()["results"][0]["action"] == "deduplicated"

        # 3. Auto-resolve incident on recovery
        r3 = client.post("/api/v1/webhooks/alertmanager", json=resolved_payload)
        assert r3.status_code == 200
        assert r3.json()["results"][0]["action"] == "auto-resolved"

        # 4. Verify final persisted ticket state
        ticket = client.get(f"/api/v1/incidents/{inc_num}")
        assert ticket.status_code == 200
        body = ticket.json()
        assert body["state"] == "Resolved"
        assert body["priority"] == "P2"
        assert body["sla_target_mins"] == 60
        assert body["resolved_at"] is not None