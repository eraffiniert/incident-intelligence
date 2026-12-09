from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query

from . import incidents, runs
from .runs import Worker
from .scenarios import Scenario
from .schemas import (
    Archive,
    EvidenceCreate,
    EvidenceImport,
    EvidenceType,
    IncidentCreate,
    IncidentPatch,
    RunCreate,
    Severity,
    Status,
    TimelineCreate,
    Transition,
    Versioned,
)
from .settings import MAX_EVIDENCE, MODEL, Settings
from .store import Database, Problem

Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[int, Query(ge=0, le=2_147_483_647)]


def build_router(
    db: Database,
    scenario: Scenario,
    worker: Worker,
    settings: Settings,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/health")
    def health() -> dict[str, Any]:
        with db.connect() as conn:
            conn.execute("SELECT id FROM incidents LIMIT 1").fetchone()
        if not worker.running:
            raise Problem(503, "worker_unavailable", "The analysis worker is unavailable.")
        return {"status": "ready", "database": "ready", "worker": "ready", "mode": "mock"}

    @router.get("/config/public")
    def public_config() -> dict[str, Any]:
        return {
            "mode": "mock",
            "model": MODEL,
            "live_ready": False,
            "max_run_seconds": settings.run_seconds,
            "max_tool_calls_per_run": settings.tool_calls,
            "max_evidence": MAX_EVIDENCE,
        }

    @router.get("/incidents")
    def list_incidents(
        q: Annotated[str, Query(max_length=120)] = "",
        status: Status | None = None,
        severity: Severity | None = None,
        archived: bool = False,
        sort: Literal["updated", "started", "severity"] = "updated",
        limit: Limit = 50,
        cursor: Cursor = 0,
    ) -> dict[str, Any]:
        with db.connect() as conn:
            return incidents.incident_list(
                conn, q.strip(), status, severity, archived, sort, limit, cursor
            )

    @router.post("/incidents", status_code=201)
    def create_incident(data: IncidentCreate) -> dict[str, Any]:
        with db.connect(write=True) as conn:
            identifier = incidents.create_incident(conn, data)
            return incidents.incident_view(incidents.incident_row(conn, identifier))

    @router.get("/incidents/{incident_id}")
    def get_incident(incident_id: UUID) -> dict[str, Any]:
        with db.connect() as conn:
            return incidents.incident_view(incidents.incident_row(conn, str(incident_id)))

    @router.patch("/incidents/{incident_id}")
    def patch_incident(incident_id: UUID, data: IncidentPatch) -> dict[str, Any]:
        with db.connect(write=True) as conn:
            return incidents.patch_incident(conn, str(incident_id), data)

    @router.post("/incidents/{incident_id}/archive")
    def archive_incident(incident_id: UUID, data: Archive) -> dict[str, Any]:
        with db.connect(write=True) as conn:
            return incidents.archive_incident(conn, str(incident_id), data)

    @router.post("/incidents/{incident_id}/transitions")
    def transition(incident_id: UUID, data: Transition) -> dict[str, Any]:
        with db.connect(write=True) as conn:
            return incidents.transition(conn, str(incident_id), data)

    @router.get("/incidents/{incident_id}/timeline")
    def list_timeline(incident_id: UUID, limit: Limit = 50, cursor: Cursor = 0) -> dict[str, Any]:
        with db.connect() as conn:
            return incidents.timeline_list(conn, str(incident_id), limit, cursor)

    @router.post("/incidents/{incident_id}/timeline", status_code=201)
    def add_timeline(incident_id: UUID, data: TimelineCreate) -> dict[str, Any]:
        with db.connect(write=True) as conn:
            return incidents.add_manual_event(conn, str(incident_id), data)

    @router.get("/incidents/{incident_id}/evidence")
    def list_evidence(
        incident_id: UUID,
        type: EvidenceType | None = None,
        service: Annotated[str | None, Query(max_length=120)] = None,
        limit: Limit = 50,
        cursor: Cursor = 0,
    ) -> dict[str, Any]:
        with db.connect() as conn:
            return incidents.evidence_list(conn, str(incident_id), type, service, limit, cursor)

    @router.post("/incidents/{incident_id}/evidence", status_code=201)
    def add_evidence(incident_id: UUID, data: EvidenceCreate) -> dict[str, Any]:
        with db.connect(write=True) as conn:
            return incidents.add_evidence_batch(
                conn, str(incident_id), data.expected_version, [data]
            )[0]

    @router.post("/incidents/{incident_id}/evidence/import", status_code=201)
    def import_evidence(incident_id: UUID, data: EvidenceImport) -> dict[str, int]:
        with db.connect(write=True) as conn:
            records = incidents.add_evidence_batch(
                conn, str(incident_id), data.expected_version, data.items
            )
            return {"imported": len(records)}

    @router.get("/incidents/{incident_id}/evidence/{evidence_id}")
    def get_evidence(incident_id: UUID, evidence_id: UUID) -> dict[str, Any]:
        with db.connect() as conn:
            return dict(incidents.evidence_row(conn, str(incident_id), str(evidence_id)))

    @router.get("/incidents/{incident_id}/runs")
    def list_runs(incident_id: UUID, limit: Limit = 50, cursor: Cursor = 0) -> dict[str, Any]:
        with db.connect() as conn:
            return runs.list_runs(conn, str(incident_id), limit, cursor)

    @router.post("/incidents/{incident_id}/runs", status_code=202)
    def start_run(
        incident_id: UUID,
        data: RunCreate,
        idempotency_key: Annotated[
            str | None,
            Header(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9._:-]+$"),
        ] = None,
    ) -> dict[str, str]:
        with db.connect(write=True) as conn:
            return {"run_id": runs.create_run(conn, str(incident_id), data, idempotency_key)}

    @router.get("/incidents/{incident_id}/runs/{run_id}")
    def get_run(incident_id: UUID, run_id: UUID) -> dict[str, Any]:
        with db.connect() as conn:
            return runs.get_run(conn, str(incident_id), str(run_id))

    @router.post("/incidents/{incident_id}/runs/{run_id}/cancel")
    def cancel_run(incident_id: UUID, run_id: UUID) -> dict[str, Any]:
        with db.connect(write=True) as conn:
            return runs.cancel_run(conn, str(incident_id), str(run_id))

    @router.get("/scenarios")
    def scenarios() -> dict[str, Any]:
        return {"items": [scenario.public_view()]}

    @router.post("/scenarios/{slug}/start", status_code=201)
    def start_scenario(slug: str) -> dict[str, Any]:
        if slug != scenario.slug:
            raise Problem(404, "scenario_not_found", "Scenario not found.")
        with db.connect(write=True) as conn:
            return scenario.start(conn)

    @router.post("/incidents/{incident_id}/scenario/advance")
    def advance_scenario(incident_id: UUID, data: Versioned) -> dict[str, Any]:
        with db.connect(write=True) as conn:
            return scenario.advance(conn, str(incident_id), data.expected_version)

    return router
