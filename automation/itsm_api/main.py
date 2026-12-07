"""UniBridge ITSM & Cloud Governance API.

Receives Prometheus Alertmanager webhooks and turns them into deduplicated,
ServiceNow-aligned ITIL incidents (P1-P4 SLA targets, auto-resolution on
recovery), and runs a read-only AWS security-drift / FinOps audit via Boto3
using the EC2 IAM role (no static credentials).

Endpoints
---------
GET  /health                            Liveness probe
GET  /ready                             Readiness probe (checks the SQLite DB)
GET  /metrics                           Prometheus text exposition (incident/SLA gauges)
POST /api/v1/webhooks/alertmanager      Alertmanager webhook receiver
GET  /api/v1/incidents                  List incidents (filters + pagination)
GET  /api/v1/incidents/{number}         Fetch one incident
GET  /api/v1/stats                      Operational summary (counts, SLA breaches, MTTR)
POST /api/v1/audit/run                  Run the live AWS audit
"""

import os
import sqlite3
import threading
from collections import Counter
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from aws_auditor import run_aws_audit
from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import BaseModel

DB_PATH = os.getenv("DB_PATH", "/data/incidents.db")

SLA_TARGETS_MINS = {
    "P1": 15,
    "P2": 60,
    "P3": 240,
    "P4": 480,
}

# Serialises incident-number allocation + insert so concurrent webhooks
# cannot mint duplicate INC numbers (SQLite has no sequence type).
_db_write_lock = threading.Lock()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="UniBridge ITSM & Cloud Governance API",
    description=(
        "ServiceNow-aligned ITIL incident automation and AWS "
        "security/FinOps auditing for the UniBridge hybrid-cloud "
        "reference architecture."
    ),
    version="2.0.0",
    lifespan=lifespan,
)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db() -> None:
    parent = os.path.dirname(DB_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with get_conn() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                number TEXT UNIQUE NOT NULL,
                fingerprint TEXT NOT NULL,
                short_description TEXT NOT NULL,
                description TEXT NOT NULL,
                priority TEXT NOT NULL,
                sla_target_mins INTEGER NOT NULL,
                state TEXT NOT NULL,
                service TEXT NOT NULL,
                assignment_group TEXT NOT NULL,
                runbook_id TEXT NOT NULL,
                opened_at TEXT NOT NULL,
                resolved_at TEXT
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_incidents_fingerprint "
            "ON incidents (fingerprint, state)"
        )


class AlertItem(BaseModel):
    status: str
    labels: dict[str, str] = {}
    annotations: dict[str, str] = {}
    fingerprint: str | None = None


class AlertmanagerPayload(BaseModel):
    status: str
    alerts: list[AlertItem]


def normalise_priority(raw: str | None) -> str:
    priority = (raw or "P3").strip().upper()
    return priority if priority in SLA_TARGETS_MINS else "P3"


def generate_incident_number(conn: sqlite3.Connection) -> str:
    """Next INC number from the current maximum (not COUNT(*), which
    collides after deletions). Caller must hold _db_write_lock."""
    row = conn.execute(
        "SELECT COALESCE(MAX(CAST(substr(number, 4) AS INTEGER)), 1000) AS mx "
        "FROM incidents"
    ).fetchone()
    return f"INC{row['mx'] + 1:07d}"


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def serialise_incident(row: sqlite3.Row) -> dict[str, Any]:
    """Incident row plus computed SLA fields (due time, breach flag)."""
    inc = dict(row)
    opened = _parse_ts(inc.get("opened_at"))
    resolved = _parse_ts(inc.get("resolved_at"))
    if opened is not None:
        due = opened + timedelta(minutes=inc["sla_target_mins"])
        inc["sla_due_at"] = due.isoformat()
        end = resolved or datetime.now(UTC)
        inc["sla_breached"] = end > due
        inc["elapsed_mins"] = round((end - opened).total_seconds() / 60, 2)
    else:
        inc["sla_due_at"] = None
        inc["sla_breached"] = False
        inc["elapsed_mins"] = None
    return inc


@app.get("/health", tags=["Operations"])
def health_check() -> dict[str, str]:
    return {"status": "healthy", "service": "unibridge-itsm-api"}


@app.get("/ready", tags=["Operations"])
def readiness_check() -> dict[str, Any]:
    try:
        with get_conn() as conn:
            conn.execute("SELECT 1 FROM incidents LIMIT 1").fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail=f"database not ready: {exc}") from exc
    return {"status": "ready", "database": "ok"}


@app.get("/metrics", tags=["Operations"])
def prometheus_metrics() -> Response:
    """Live Prometheus exposition scraped from the incident store."""
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT priority, state, opened_at, resolved_at, sla_target_mins "
            "FROM incidents"
        ).fetchall()]

    open_counts = Counter(r["priority"] for r in rows if r["state"] != "Resolved")
    total_counts = Counter(r["priority"] for r in rows)

    def _breached(row: dict[str, Any]) -> bool:
        opened = _parse_ts(row.get("opened_at"))
        if opened is None:
            return False
        due = opened + timedelta(minutes=row["sla_target_mins"])
        return (_parse_ts(row.get("resolved_at")) or datetime.now(UTC)) > due

    breached = sum(1 for row in rows if _breached(row))

    lines = [
        "# HELP unibridge_incidents_total Incidents by priority and state",
        "# TYPE unibridge_incidents_total gauge",
    ]
    for priority in sorted(SLA_TARGETS_MINS):
        lines.append(
            f'unibridge_incidents_total{{priority="{priority}",state="open"}} '
            f"{open_counts.get(priority, 0)}"
        )
        lines.append(
            f'unibridge_incidents_total{{priority="{priority}",state="all"}} '
            f"{total_counts.get(priority, 0)}"
        )
    lines += [
        "# HELP unibridge_sla_breaches_total Incidents that breached their SLA target",
        "# TYPE unibridge_sla_breaches_total gauge",
        f"unibridge_sla_breaches_total {breached}",
        "# HELP unibridge_incidents_resolved_total Resolved incidents",
        "# TYPE unibridge_incidents_resolved_total gauge",
        f"unibridge_incidents_resolved_total {sum(1 for r in rows if r['state'] == 'Resolved')}",
    ]
    return Response(content="\n".join(lines) + "\n",
                    media_type="text/plain; version=0.0.4; charset=utf-8")


@app.post("/api/v1/webhooks/alertmanager", tags=["ITSM Webhooks"])
def receive_alertmanager_webhook(payload: AlertmanagerPayload) -> dict[str, Any]:
    """Ingests Prometheus Alertmanager webhooks and creates or auto-resolves ITIL incidents."""
    now = datetime.now(UTC).isoformat()
    processed: list[dict[str, str]] = []

    with _db_write_lock, get_conn() as conn:
        for alert in payload.alerts:
            labels = alert.labels
            annotations = alert.annotations
            alertname = labels.get("alertname", "UnknownAlert")
            instance = labels.get("instance", "hybrid-estate")
            fingerprint = alert.fingerprint or f"{alertname}:{instance}"
            priority = normalise_priority(labels.get("priority"))
            service = labels.get("service", "core-infrastructure")
            runbook = labels.get("runbook", "RB-000")
            short_desc = annotations.get("summary", f"{priority}: {alertname} on {instance}")
            desc = annotations.get("description", "Automated alert generated by Prometheus.")

            existing = conn.execute(
                "SELECT * FROM incidents WHERE fingerprint = ? AND state != 'Resolved' ORDER BY id DESC LIMIT 1",
                (fingerprint,),
            ).fetchone()

            if alert.status == "firing":
                if existing:
                    processed.append({"action": "deduplicated", "number": existing["number"]})
                else:
                    inc_num = generate_incident_number(conn)
                    sla = SLA_TARGETS_MINS.get(priority, 240)
                    conn.execute(
                        """
                        INSERT INTO incidents
                        (number, fingerprint, short_description, description, priority, sla_target_mins,
                         state, service, assignment_group, runbook_id, opened_at)
                        VALUES (?, ?, ?, ?, ?, ?, 'New', ?, 'ITS-Cloud-Campus-Infrastructure', ?, ?)
                        """,
                        (inc_num, fingerprint, short_desc, desc, priority, sla, service, runbook, now),
                    )
                    processed.append({"action": "created", "number": inc_num, "priority": priority})

            elif alert.status == "resolved" and existing:
                conn.execute(
                    "UPDATE incidents SET state = 'Resolved', resolved_at = ? WHERE id = ?",
                    (now, existing["id"]),
                )
                processed.append({"action": "auto-resolved", "number": existing["number"]})

    return {"received_alerts": len(payload.alerts), "results": processed}


@app.get("/api/v1/incidents", tags=["ITIL Incidents"])
def list_incidents(
    state: str | None = Query(None, pattern="^(New|Resolved)$",
                                  description="Filter by state: New or Resolved"),
    priority: str | None = Query(None, pattern="^P[1-4]$",
                                     description="Filter by priority: P1, P2, P3, P4"),
    limit: int = Query(100, ge=1, le=1000, description="Max rows to return"),
    offset: int = Query(0, ge=0, description="Rows to skip"),
) -> dict[str, Any]:
    """Returns ServiceNow-compatible ITIL incident records (paginated)."""
    clauses, params = ["1=1"], []
    if state:
        clauses.append("state = ?")
        params.append(state)
    if priority:
        clauses.append("priority = ?")
        params.append(priority)
    where = " AND ".join(clauses)

    with get_conn() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) AS c FROM incidents WHERE {where}", params
        ).fetchone()["c"]
        rows = [serialise_incident(r) for r in conn.execute(
            f"SELECT * FROM incidents WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()]
    return {"count": total, "incidents": rows, "limit": limit, "offset": offset}


@app.get("/api/v1/incidents/{incident_number}", tags=["ITIL Incidents"])
def get_incident(incident_number: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE number = ?", (incident_number,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Incident {incident_number} not found")
    return serialise_incident(row)


@app.get("/api/v1/stats", tags=["ITIL Incidents"])
def incident_stats() -> dict[str, Any]:
    """Operational summary: volume by priority/state, SLA breaches, MTTR."""
    with get_conn() as conn:
        rows = [serialise_incident(r) for r in conn.execute(
            "SELECT * FROM incidents"
        ).fetchall()]

    resolved = [r for r in rows if r["state"] == "Resolved"]
    resolution_mins = [r["elapsed_mins"] for r in resolved if r["elapsed_mins"] is not None]
    return {
        "total_incidents": len(rows),
        "open_incidents": sum(1 for r in rows if r["state"] != "Resolved"),
        "resolved_incidents": len(resolved),
        "by_priority": dict(sorted(Counter(r["priority"] for r in rows).items())),
        "by_priority_open": dict(sorted(
            Counter(r["priority"] for r in rows if r["state"] != "Resolved").items()
        )),
        "sla_breached_total": sum(1 for r in rows if r["sla_breached"]),
        "sla_breached_open": sum(
            1 for r in rows if r["sla_breached"] and r["state"] != "Resolved"
        ),
        "mttr_minutes": (
            round(sum(resolution_mins) / len(resolution_mins), 2)
            if resolution_mins else None
        ),
    }


@app.post("/api/v1/audit/run", tags=["AWS Security & FinOps Audit"])
def trigger_aws_audit(
    create_tickets: bool = Query(False, description="Automatically open P3 tickets for any audit findings")
) -> dict[str, Any]:
    """Executes a live AWS eu-west-2 Security Drift & FinOps audit using the EC2 IAM Role."""
    try:
        report = run_aws_audit()
    except Exception as exc:  # noqa: BLE001 - boundary: any Boto3 failure becomes a 500
        raise HTTPException(status_code=500, detail=f"AWS audit failed: {exc}") from exc

    created_tickets: list[str] = []
    if create_tickets and report["findings"]:
        now = datetime.now(UTC).isoformat()
        with _db_write_lock, get_conn() as conn:
            for finding in report["findings"]:
                fp = f"audit:{finding['resource']}:{finding['issue']}"
                existing = conn.execute(
                    "SELECT number FROM incidents WHERE fingerprint = ? AND state != 'Resolved'",
                    (fp,),
                ).fetchone()
                if not existing:
                    inc_num = generate_incident_number(conn)
                    conn.execute(
                        """
                        INSERT INTO incidents
                        (number, fingerprint, short_description, description, priority, sla_target_mins,
                         state, service, assignment_group, runbook_id, opened_at)
                        VALUES (?, ?, ?, ?, 'P3', 240, 'New', 'aws-governance', 'ITS-Cloud-Campus-Infrastructure', 'RB-005', ?)
                        """,
                        (inc_num, fp, f"{finding['category']}: {finding['resource']}",
                         f"{finding['issue']} | Action: {finding['recommendation']}", now),
                    )
                    created_tickets.append(inc_num)

    report["created_tickets"] = created_tickets
    return report
