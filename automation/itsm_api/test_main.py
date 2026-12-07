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
        # SLA fields computed on read: due = opened + 60m, resolved in time
        assert body["sla_due_at"] is not None
        assert body["sla_breached"] is False


def test_ready_and_metrics_endpoints():
    with TestClient(app) as client:
        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json()["database"] == "ok"

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "unibridge_incidents_total" in metrics.text
        assert 'priority="P2",state="all"' in metrics.text


def test_list_filters_pagination_and_404():
    with TestClient(app) as client:
        listed = client.get("/api/v1/incidents", params={"priority": "P2", "limit": 1})
        assert listed.status_code == 200
        body = listed.json()
        assert body["limit"] == 1 and body["count"] >= 1
        assert len(body["incidents"]) == 1
        assert all(i["priority"] == "P2" for i in body["incidents"])

        # Invalid filter values are rejected by query validation
        assert client.get("/api/v1/incidents", params={"priority": "P9"}).status_code == 422
        assert client.get("/api/v1/incidents", params={"state": "Bogus"}).status_code == 422
        assert client.get("/api/v1/incidents/INC9999999").status_code == 404


def test_stats_endpoint_shape():
    with TestClient(app) as client:
        stats = client.get("/api/v1/stats")
        assert stats.status_code == 200
        body = stats.json()
        assert body["total_incidents"] >= 1
        assert body["resolved_incidents"] >= 1
        assert body["by_priority"]["P2"] >= 1
        assert body["mttr_minutes"] is not None
        assert isinstance(body["sla_breached_total"], int)


def test_unknown_priority_label_falls_back_to_p3():
    payload = {
        "status": "firing",
        "alerts": [{
            "status": "firing",
            "fingerprint": "fp-weird-priority",
            "labels": {"alertname": "OddAlert", "priority": "P9-CUSTOM",
                       "service": "campus-portal", "runbook": "RB-003"},
            "annotations": {"summary": "odd priority label"},
        }],
    }
    with TestClient(app) as client:
        res = client.post("/api/v1/webhooks/alertmanager", json=payload)
        assert res.json()["results"][0]["priority"] == "P3"
        inc = client.get(f"/api/v1/incidents/{res.json()['results'][0]['number']}")
        assert inc.json()["priority"] == "P3"
        assert inc.json()["sla_target_mins"] == 240