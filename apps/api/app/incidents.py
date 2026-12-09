import hashlib
import json
import sqlite3
from typing import Any
from uuid import UUID

from .schemas import (
    Archive,
    EvidenceInput,
    IncidentCreate,
    IncidentPatch,
    TimelineCreate,
    Transition,
)
from .settings import MAX_EVIDENCE
from .store import Problem, canonical, iso, new_id, now, page

OPERATOR = "Local operator"
SIMULATOR = "Scenario simulator"

TRANSITIONS = {
    "DETECTED": ("TRIAGED",),
    "TRIAGED": ("INVESTIGATING",),
    "INVESTIGATING": ("MITIGATING",),
    "MITIGATING": ("INVESTIGATING", "MONITORING"),
    "MONITORING": ("INVESTIGATING", "RESOLVED"),
    "RESOLVED": ("REVIEW", "INVESTIGATING"),
    "REVIEW": (),  # Closing requires the RCA review workflow.
    "CLOSED": ("REVIEW",),
}


def incident_row(conn: sqlite3.Connection, incident_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM incidents WHERE id=?", (incident_id,)
    ).fetchone()
    if row is None:
        raise Problem(404, "incident_not_found", "Incident not found.")
    return row


def incident_view(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["public_ref"] = f"INC-{result.pop('number'):04}"
    result.pop("scenario_started_at")
    result["impact"] = json.loads(result.pop("impact_json"))
    result["allowed_transitions"] = (
        TRANSITIONS[result["status"]] if result["archived_at"] is None else ()
    )
    return result


def incident_list(
    conn: sqlite3.Connection,
    query: str,
    status: str | None,
    severity: str | None,
    archived: bool,
    sort: str,
    limit: int,
    cursor: int,
) -> dict[str, Any]:
    order = {
        "updated": "updated_at DESC, number DESC",
        "started": "started_at DESC, number DESC",
        "severity": """CAST(CASE severity WHEN 'UNKNOWN' THEN '5'
                         ELSE substr(severity, 4) END AS INT), number DESC""",
    }[sort]
    rows = conn.execute(
        f"""SELECT * FROM incidents
            WHERE ((archived_at IS NOT NULL)=?)
            AND (? IS NULL OR status=?) AND (? IS NULL OR severity=?)
            AND instr(lower(title || ' ' || service || ' ' || printf('INC-%04d', number)), lower(?))>0
            ORDER BY {order} LIMIT ? OFFSET ?""",
        (archived, status, status, severity, severity, query, limit + 1, cursor),
    )
    return page([incident_view(row) for row in rows], limit, cursor)


def mutable_incident(
    conn: sqlite3.Connection,
    incident_id: str,
    expected_version: int,
) -> sqlite3.Row:
    row = incident_row(conn, incident_id)
    if row["archived_at"] is not None:
        raise Problem(409, "archived_incident", "Archived incidents are read-only.")
    if row["version"] != expected_version:
        raise Problem(409, "version_conflict", "This incident changed. Refresh and retry.")
    return row


def bump_version(conn: sqlite3.Connection, incident_id: str, at: str) -> None:
    conn.execute(
        "UPDATE incidents SET version=version+1, updated_at=? WHERE id=?",
        (at, incident_id),
    )


def audit(
    conn: sqlite3.Connection,
    incident_id: str,
    event: str,
    entity_id: str,
    at: str,
    *,
    actor: str = OPERATOR,
    before: Any = None,
    after: Any = None,
    reason: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO audit (id, incident_id, actor, event_type, entity_id, before_json,
           after_json, reason, occurred_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            new_id(),
            incident_id,
            actor,
            event,
            entity_id,
            canonical(before) if before is not None else None,
            canonical(after) if after is not None else None,
            reason,
            at,
        ),
    )


def add_timeline(
    conn: sqlite3.Connection,
    incident_id: str,
    *,
    kind: str,
    actor: str,
    source: str,
    description: str,
    occurred_at: str,
    recorded_at: str,
    evidence_id: str | None = None,
) -> dict[str, Any]:
    event = {
        "id": new_id(),
        "incident_id": incident_id,
        "type": kind,
        "actor": actor,
        "source": source,
        "description": description,
        "occurred_at": occurred_at,
        "recorded_at": recorded_at,
        "evidence_id": evidence_id,
    }
    conn.execute(
        """INSERT INTO timeline (id, incident_id, type, actor, source, description, occurred_at,
           recorded_at, evidence_id) VALUES (:id, :incident_id, :type, :actor, :source,
           :description, :occurred_at, :recorded_at, :evidence_id)""",
        event,
    )
    return event


def create_incident(
    conn: sqlite3.Connection,
    data: IncidentCreate,
    *,
    scenario_slug: str | None = None,
) -> str:
    incident_id, at = new_id(), now()
    conn.execute(
        """INSERT INTO incidents (id, title, service, description, severity, status, impact_json,
           started_at, scenario_slug, scenario_step, scenario_started_at, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, 'DETECTED', ?, ?, ?, ?, ?, ?, ?)""",
        (
            incident_id,
            data.title,
            data.service,
            data.description,
            data.severity,
            canonical(data.impact.model_dump(mode="json")),
            iso(data.started_at),
            scenario_slug,
            0 if scenario_slug else None,
            iso(data.started_at) if scenario_slug else None,
            at,
            at,
        ),
    )
    add_timeline(
        conn,
        incident_id,
        kind="detected",
        actor=SIMULATOR if scenario_slug else OPERATOR,
        source="Checkout simulation" if scenario_slug else "Incident workspace",
        description="Incident detected.",
        occurred_at=iso(data.started_at),
        recorded_at=at,
    )
    audit(conn, incident_id, "incident.created", incident_id, at, after={"scenario": scenario_slug})
    return incident_id


def patch_incident(
    conn: sqlite3.Connection,
    incident_id: str,
    data: IncidentPatch,
) -> dict[str, Any]:
    previous = incident_view(mutable_incident(conn, incident_id, data.expected_version))
    at = now()
    conn.execute(
        """UPDATE incidents SET title=coalesce(?,title), service=coalesce(?,service),
           description=coalesce(?,description), severity=coalesce(?,severity),
           impact_json=coalesce(?,impact_json), started_at=coalesce(?,started_at),
           version=version+1, updated_at=? WHERE id=?""",
        (
            data.title,
            data.service,
            data.description,
            data.severity,
            canonical(data.impact.model_dump(mode="json")) if data.impact is not None else None,
            iso(data.started_at) if data.started_at is not None else None,
            at,
            incident_id,
        ),
    )
    current = incident_view(incident_row(conn, incident_id))
    fields = data.model_fields_set - {"expected_version"}
    audit(
        conn,
        incident_id,
        "incident.updated",
        incident_id,
        at,
        before={key: previous[key] for key in fields},
        after={key: current[key] for key in fields},
    )
    return current


def active_run(conn: sqlite3.Connection, incident_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT id, status FROM runs WHERE incident_id=? AND status IN ('queued', 'running')",
        (incident_id,),
    ).fetchone()
    return row


def archive_incident(conn: sqlite3.Connection, incident_id: str, data: Archive) -> dict[str, Any]:
    mutable_incident(conn, incident_id, data.expected_version)
    if active_run(conn, incident_id):
        raise Problem(409, "run_active", "Wait for the active run or cancel it before archiving.")
    at = now()
    conn.execute(
        "UPDATE incidents SET archived_at=?, updated_at=?, version=version+1 WHERE id=?",
        (at, at, incident_id),
    )
    audit(conn, incident_id, "incident.archived", incident_id, at, reason=data.reason)
    return incident_view(incident_row(conn, incident_id))


def evidence_row(conn: sqlite3.Connection, incident_id: str, evidence_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM evidence WHERE incident_id=? AND id=?",
        (incident_id, evidence_id),
    ).fetchone()
    if row is None:
        raise Problem(404, "evidence_not_found", "Evidence not found in this incident.")
    return row


def linked_evidence(conn: sqlite3.Connection, incident_id: str, evidence_id: UUID) -> sqlite3.Row:
    try:
        return evidence_row(conn, incident_id, str(evidence_id))
    except Problem as error:
        raise Problem(422, "evidence_out_of_scope", "Use evidence from this incident.") from error


def transition(conn: sqlite3.Connection, incident_id: str, data: Transition) -> dict[str, Any]:
    current = mutable_incident(conn, incident_id, data.expected_version)
    if (
        data.to_status not in TRANSITIONS[current["status"]]
        or current["status"] != data.from_status
    ):
        raise Problem(409, "invalid_transition", "This lifecycle transition is unavailable.")
    evidence = [linked_evidence(conn, incident_id, item) for item in data.evidence_ids]
    recovery = next((item["id"] for item in evidence if item["type"] == "recovery"), None)
    if data.to_status == "RESOLVED" and recovery is None:
        raise Problem(422, "recovery_evidence_required", "Select documented recovery evidence.")

    at = now()
    resolved_at = current["resolved_at"]
    if data.to_status == "RESOLVED":
        resolved_at = at
    elif data.to_status == "INVESTIGATING":
        resolved_at = None
    conn.execute(
        """UPDATE incidents SET status=?, resolved_at=?, updated_at=?, version=version+1
           WHERE id=?""",
        (data.to_status, resolved_at, at, incident_id),
    )
    add_timeline(
        conn,
        incident_id,
        kind="status",
        actor=OPERATOR,
        source="Incident workspace",
        description=f"{data.from_status.title()} → {data.to_status.title()}: {data.reason}",
        occurred_at=at,
        recorded_at=at,
        evidence_id=recovery or (evidence[0]["id"] if evidence else None),
    )
    audit(
        conn,
        incident_id,
        "incident.transitioned",
        incident_id,
        at,
        before={"status": data.from_status},
        after={"status": data.to_status, "evidence_ids": [str(item) for item in data.evidence_ids]},
        reason=data.reason,
    )
    return incident_view(incident_row(conn, incident_id))


def check_evidence_capacity(conn: sqlite3.Connection, incident_id: str, additional: int) -> None:
    count = conn.execute(
        "SELECT count(*) FROM evidence WHERE incident_id=?",
        (incident_id,),
    ).fetchone()[0]
    if count + additional > MAX_EVIDENCE:
        raise Problem(
            422, "evidence_limit", f"An incident can hold up to {MAX_EVIDENCE} evidence items."
        )


def append_evidence(
    conn: sqlite3.Connection,
    incident_id: str,
    data: EvidenceInput,
    at: str,
    *,
    evidence_id: str,
    public_ref: str,
    released_step: int | None = None,
) -> dict[str, Any]:
    if data.supersedes_id is not None:
        linked_evidence(conn, incident_id, data.supersedes_id)
    actor = OPERATOR if released_step is None else SIMULATOR
    record = {
        "id": evidence_id,
        "incident_id": incident_id,
        "public_ref": public_ref,
        "type": data.type,
        "service": data.service,
        "source": data.source,
        "summary": data.summary,
        "content": data.content,
        "sha256": hashlib.sha256(data.content.encode("utf-8")).hexdigest(),
        "occurred_at": iso(data.occurred_at),
        "recorded_at": at,
        "created_by": actor,
        "supersedes_id": str(data.supersedes_id) if data.supersedes_id is not None else None,
        "released_step": released_step,
    }
    conn.execute(
        """INSERT INTO evidence (id, incident_id, public_ref, type, service, source, summary,
           content, sha256, occurred_at, recorded_at, created_by, supersedes_id, released_step)
           VALUES (:id, :incident_id, :public_ref, :type, :service, :source, :summary, :content,
           :sha256, :occurred_at, :recorded_at, :created_by, :supersedes_id, :released_step)""",
        record,
    )
    add_timeline(
        conn,
        incident_id,
        kind=data.type,
        actor=actor,
        source=data.source,
        description=data.summary,
        occurred_at=iso(data.occurred_at),
        recorded_at=at,
        evidence_id=evidence_id,
    )
    audit(
        conn,
        incident_id,
        "evidence.recorded",
        evidence_id,
        at,
        actor=actor,
        after={"sha256": record["sha256"], "supersedes_id": record["supersedes_id"]},
    )
    return record


def add_evidence_batch(
    conn: sqlite3.Connection,
    incident_id: str,
    expected_version: int,
    items: list[EvidenceInput],
) -> list[dict[str, Any]]:
    mutable_incident(conn, incident_id, expected_version)
    check_evidence_capacity(conn, incident_id, len(items))
    initial = conn.execute(
        "SELECT count(*) FROM evidence WHERE incident_id=? AND released_step IS NULL",
        (incident_id,),
    ).fetchone()[0]
    at = now()
    result = [
        append_evidence(
            conn,
            incident_id,
            item,
            at,
            evidence_id=new_id(),
            public_ref=f"E-M{initial + idx:03}",
        )
        for idx, item in enumerate(items, start=1)
    ]
    bump_version(conn, incident_id, at)
    return result


def evidence_list(
    conn: sqlite3.Connection,
    incident_id: str,
    kind: str | None,
    service: str | None,
    limit: int,
    cursor: int,
) -> dict[str, Any]:
    incident_row(conn, incident_id)
    rows = conn.execute(
        """SELECT id, incident_id, public_ref, type, service, source, summary, occurred_at,
           recorded_at, created_by, sha256, supersedes_id, released_step FROM evidence
           WHERE incident_id=? AND (? IS NULL OR type=?) AND (? IS NULL OR service=?)
           ORDER BY occurred_at, recorded_at, public_ref LIMIT ? OFFSET ?""",
        (incident_id, kind, kind, service, service, limit + 1, cursor),
    )
    return page([dict(row) for row in rows], limit, cursor)


def timeline_list(
    conn: sqlite3.Connection,
    incident_id: str,
    limit: int,
    cursor: int,
) -> dict[str, Any]:
    incident_row(conn, incident_id)
    rows = conn.execute(
        """SELECT * FROM timeline WHERE incident_id=? ORDER BY occurred_at, recorded_at, rowid
           LIMIT ? OFFSET ?""",
        (incident_id, limit + 1, cursor),
    )
    return page([dict(row) for row in rows], limit, cursor)


def add_manual_event(
    conn: sqlite3.Connection,
    incident_id: str,
    data: TimelineCreate,
) -> dict[str, Any]:
    mutable_incident(conn, incident_id, data.expected_version)
    if data.evidence_id is not None:
        linked_evidence(conn, incident_id, data.evidence_id)
    at = now()
    event = add_timeline(
        conn,
        incident_id,
        kind=data.type,
        actor=OPERATOR,
        source=data.source,
        description=data.description,
        occurred_at=iso(data.occurred_at),
        recorded_at=at,
        evidence_id=str(data.evidence_id) if data.evidence_id is not None else None,
    )
    audit(conn, incident_id, "timeline.recorded", event["id"], at)
    bump_version(conn, incident_id, at)
    return event
