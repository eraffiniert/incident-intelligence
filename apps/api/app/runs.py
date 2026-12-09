import hashlib
import json
import logging
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from time import monotonic, perf_counter
from typing import Any
from uuid import UUID

from .analysis import (
    EVIDENCE_FIELDS,
    ROLES,
    AnalysisError,
    MockProvider,
    Provider,
    Role,
    SnapshotTools,
    ToolBudget,
    ToolEvent,
    validate_output,
)
from .incidents import active_run, incident_row, incident_view, mutable_incident
from .schemas import RunCreate
from .settings import MODEL, Settings
from .store import Database, Problem, canonical, iso, new_id, now, page

PROMPT_VERSION = "mock-rules/1.0"
LOGGER = logging.getLogger("uvicorn.error")
RUN_SELECT = """SELECT r.*, s.incident_version, s.sha256 AS snapshot_sha,
                s.created_at AS snapshot_created_at FROM runs r
                JOIN snapshots s ON s.id=r.snapshot_id"""


def create_run(
    conn: sqlite3.Connection,
    incident_id: str,
    data: RunCreate,
    idempotency_key: str | None,
) -> str:
    request_hash = hashlib.sha256(
        canonical(data.model_dump(mode="json")).encode("utf-8")
    ).hexdigest()
    if idempotency_key is not None:
        existing = conn.execute(
            """SELECT id, request_hash FROM runs WHERE incident_id=? AND idempotency_key=?""",
            (incident_id, idempotency_key),
        ).fetchone()
        if existing:
            if request_hash != existing["request_hash"]:
                raise Problem(
                    409, "idempotency_conflict", "This retry key belongs to a different request."
                )
            return str(existing["id"])
    current = mutable_incident(conn, incident_id, data.expected_version)
    if active_run(conn, incident_id):
        raise Problem(409, "run_active", "An analysis is already queued or running.")

    evidence = conn.execute(
        "SELECT * FROM evidence WHERE incident_id=? ORDER BY occurred_at, recorded_at, public_ref",
        (incident_id,),
    ).fetchall()
    timeline = conn.execute(
        "SELECT * FROM timeline WHERE incident_id=? ORDER BY occurred_at, recorded_at, rowid",
        (incident_id,),
    ).fetchall()
    snapshot = canonical(
        {
            "incident": incident_view(current),
            "evidence": [dict(item) for item in evidence],
            "timeline": [dict(item) for item in timeline],
        }
    )
    snapshot_id, run_id, at = new_id(), new_id(), now()
    conn.execute(
        """INSERT INTO snapshots (id, incident_id, incident_version, canonical_json, sha256,
           created_at) VALUES (?, ?, ?, ?, ?, ?)""",
        (
            snapshot_id,
            incident_id,
            current["version"],
            snapshot,
            hashlib.sha256(snapshot.encode("utf-8")).hexdigest(),
            at,
        ),
    )
    conn.execute(
        """INSERT INTO runs (id, incident_id, snapshot_id, status, kind, provider, model,
           prompt_version, idempotency_key, request_hash, created_at)
           VALUES (?, ?, ?, 'queued', ?, 'mock', ?, ?, ?, ?, ?)""",
        (
            run_id,
            incident_id,
            snapshot_id,
            data.kind,
            MODEL,
            PROMPT_VERSION,
            idempotency_key,
            request_hash,
            at,
        ),
    )
    return run_id


def _run_view(row: sqlite3.Row, current_version: int) -> dict[str, Any]:
    duration = None
    if row["started_at"] and row["finished_at"]:
        elapsed = datetime.fromisoformat(row["finished_at"]) - datetime.fromisoformat(
            row["started_at"]
        )
        duration = max(0, int(elapsed.total_seconds() * 1000))
    fields = (
        "id",
        "incident_id",
        "snapshot_id",
        "incident_version",
        "kind",
        "status",
        "provider",
        "model",
        "prompt_version",
        "active_role",
        "error_code",
        "created_at",
        "started_at",
        "finished_at",
    )
    return {
        **{field: row[field] for field in fields},
        "duration_ms": duration,
        "stale": row["incident_version"] != current_version,
    }


def list_runs(
    conn: sqlite3.Connection,
    incident_id: str,
    limit: int,
    cursor: int,
) -> dict[str, Any]:
    version = incident_row(conn, incident_id)["version"]
    rows = conn.execute(
        RUN_SELECT + " WHERE r.incident_id=? ORDER BY r.created_at DESC, r.id LIMIT ? OFFSET ?",
        (incident_id, limit + 1, cursor),
    )
    return page([_run_view(row, version) for row in rows], limit, cursor)


def get_run(conn: sqlite3.Connection, incident_id: str, run_id: str) -> dict[str, Any]:
    version = incident_row(conn, incident_id)["version"]
    row = conn.execute(
        RUN_SELECT + " WHERE r.incident_id=? AND r.id=?",
        (incident_id, run_id),
    ).fetchone()
    if row is None:
        raise Problem(404, "run_not_found", "Analysis run not found in this incident.")
    run = _run_view(row, version)
    stored = conn.execute(
        "SELECT canonical_json FROM snapshots WHERE id=?",
        (row["snapshot_id"],),
    ).fetchone()
    snapshot = json.loads(stored["canonical_json"])
    run["snapshot"] = {
        "id": row["snapshot_id"],
        "sha256": row["snapshot_sha"],
        "created_at": row["snapshot_created_at"],
        "evidence": [{key: item[key] for key in EVIDENCE_FIELDS} for item in snapshot["evidence"]],
    }
    results = conn.execute(
        "SELECT * FROM agent_results WHERE run_id=? ORDER BY role DESC",
        (run_id,),
    )
    run["agents"] = [
        {
            "role": result["role"],
            "status": result["status"],
            "error_code": result["error_code"],
            "duration_ms": result["duration_ms"],
            "output": json.loads(result["output_json"]) if result["output_json"] else None,
        }
        for result in results
    ]
    events = conn.execute(
        "SELECT * FROM tool_events WHERE run_id=? ORDER BY number",
        (run_id,),
    )
    run["trace"] = [
        {
            "id": event["number"],
            "run_id": run_id,
            "role": event["role"],
            "name": event["name"],
            "args": json.loads(event["args_json"]),
            "evidence_ids": json.loads(event["evidence_ids_json"]),
            "status": event["status"],
            "duration_ms": event["duration_ms"],
            "error_code": event["error_code"],
        }
        for event in events
    ]
    return run


def cancel_run(conn: sqlite3.Connection, incident_id: str, run_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT status FROM runs WHERE incident_id=? AND id=?",
        (incident_id, run_id),
    ).fetchone()
    if row is None:
        raise Problem(404, "run_not_found", "Analysis run not found in this incident.")
    if row["status"] in ("queued", "running"):
        conn.execute(
            """UPDATE runs SET status='cancelled', finished_at=?, active_role=NULL, lease_until=NULL
               WHERE id=?""",
            (now(), run_id),
        )
    elif row["status"] != "cancelled":
        raise Problem(409, "run_finished", "This run has already finished.")
    return get_run(conn, incident_id, run_id)


class Worker:
    def __init__(self, database: Database, settings: Settings, provider: Provider | None = None):
        self.database = database
        self.settings = settings
        self.provider = provider if provider is not None else MockProvider()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._serve, name="mock-analysis", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                if self.work_once():
                    continue
            except sqlite3.Error:
                LOGGER.error('{"event":"worker_database_error","mode":"mock"}')
            self._stop.wait(0.2)

    def _claim(self) -> tuple[str, str] | None:
        with self.database.connect(write=True) as conn:
            at = datetime.now(UTC)
            conn.execute(
                """UPDATE runs SET status='interrupted', finished_at=?, error_code='lease_expired',
                   active_role=NULL, lease_until=NULL WHERE status='running' AND lease_until<=?""",
                (iso(at), iso(at)),
            )
            if conn.execute("SELECT 1 FROM runs WHERE status='running'").fetchone():
                return None
            queued = conn.execute(
                """SELECT r.id, s.canonical_json FROM runs r JOIN snapshots s ON s.id=r.snapshot_id
                   WHERE r.status='queued' ORDER BY r.created_at, r.id LIMIT 1""",
            ).fetchone()
            if queued is None:
                return None
            conn.execute(
                "UPDATE runs SET status='running', started_at=?, lease_until=? WHERE id=?",
                (iso(at), iso(at + timedelta(seconds=self.settings.run_seconds + 5)), queued["id"]),
            )
            return str(queued["id"]), str(queued["canonical_json"])

    def _checkpoint(self, run_id: str, deadline: float) -> None:
        if monotonic() >= deadline:
            raise AnalysisError("run_timeout")
        if self._stop.is_set():
            raise AnalysisError("worker_stopped")
        with self.database.connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM runs WHERE id=? AND status='running'", (run_id,)
            ).fetchone():
                raise AnalysisError("run_inactive")

    def _record_tool(self, run_id: str, event: ToolEvent) -> None:
        with self.database.connect(write=True) as conn:
            conn.execute(
                """INSERT INTO tool_events (run_id, role, name, args_json, evidence_ids_json,
                   status, error_code, duration_ms) SELECT id, ?, ?, ?, ?, ?, ?, ?
                   FROM runs WHERE id=? AND status='running'""",
                (
                    event.role,
                    event.name,
                    canonical(event.args),
                    canonical(event.evidence_ids),
                    "rejected" if event.error_code else "completed",
                    event.error_code,
                    event.duration_ms,
                    run_id,
                ),
            )

    def _run_agent(
        self,
        run_id: str,
        role: Role,
        snapshot: dict[str, Any],
        allowed_ids: set[UUID],
        budget: ToolBudget,
        deadline: float,
    ) -> bool:
        self._checkpoint(run_id, deadline)
        with self.database.connect(write=True) as conn:
            conn.execute(
                "UPDATE runs SET active_role=? WHERE id=? AND status='running'", (role, run_id)
            )
        tools = SnapshotTools(
            snapshot,
            role,
            budget,
            lambda: self._checkpoint(run_id, deadline),
            lambda event: self._record_tool(run_id, event),
        )
        started = perf_counter()
        code = None
        output = None
        try:
            self._checkpoint(run_id, deadline)
            raw = self.provider.generate(role, tools)
            self._checkpoint(run_id, deadline)
            output = validate_output(role, raw, allowed_ids).model_dump(mode="json")
        except AnalysisError as error:
            if error.code in {"budget_exceeded", "run_timeout", "worker_stopped", "run_inactive"}:
                raise
            code = error.code
        with self.database.connect(write=True) as conn:
            conn.execute(
                """INSERT INTO agent_results (run_id, role, status, output_json, duration_ms, error_code)
                   SELECT id, ?, ?, ?, ?, ? FROM runs WHERE id=? AND status='running'""",
                (
                    role,
                    "failed" if code else "completed",
                    canonical(output) if output is not None else None,
                    int((perf_counter() - started) * 1000),
                    code,
                    run_id,
                ),
            )
        return code is None

    def _finish(self, run_id: str, status: str, code: str | None) -> None:
        with self.database.connect(write=True) as conn:
            changed = conn.execute(
                """UPDATE runs SET status=?, error_code=?, finished_at=?, lease_until=NULL,
                   active_role=NULL WHERE id=? AND status='running'""",
                (status, code, now(), run_id),
            ).rowcount
        if changed:
            LOGGER.info(
                canonical(
                    {
                        "event": "run_finished",
                        "run_id": run_id,
                        "mode": "mock",
                        "status": status,
                        "error_code": code,
                    }
                )
            )

    def work_once(self) -> bool:
        job = self._claim()
        if job is None:
            return False
        run_id, payload = job
        deadline = monotonic() + self.settings.run_seconds
        budget = ToolBudget(self.settings.tool_calls)
        successes = 0
        try:
            snapshot = json.loads(payload)
            allowed = {UUID(item["id"]) for item in snapshot["evidence"]}
            for role in ROLES:
                successes += int(self._run_agent(run_id, role, snapshot, allowed, budget, deadline))
            if successes == len(ROLES):
                self._finish(run_id, "completed", None)
            else:
                self._finish(run_id, "partial" if successes else "failed", "agent_failed")
        except AnalysisError as error:
            if error.code == "run_inactive":
                return True
            status = {
                "budget_exceeded": "budget_exceeded",
                "worker_stopped": "interrupted",
            }.get(error.code, "partial" if successes else "failed")
            self._finish(run_id, status, error.code)
        except Exception:
            self._finish(run_id, "partial" if successes else "failed", "internal_worker_error")
        return True
