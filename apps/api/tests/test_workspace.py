import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.analysis import MockProvider, Role, SnapshotTools
from app.main import create_app
from app.settings import MAX_BODY_BYTES, Settings

BASE = "http://127.0.0.1:3100/api/v1"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(database=tmp_path / "test.sqlite3", web=tmp_path / "web")


@pytest.fixture
def client(settings: Settings):
    with TestClient(create_app(settings, start_worker=False), base_url=BASE) as test_client:
        yield test_client


def demo(client: TestClient) -> tuple[str, dict[str, Any]]:
    response = client.post("scenarios/checkout-degradation/start")
    assert response.status_code == 201
    result = response.json()
    return "incidents/" + result["id"], result


def current(client: TestClient, path: str) -> dict[str, Any]:
    return client.get(path).json()


def advance(client: TestClient, path: str) -> None:
    response = client.post(
        path + "/scenario/advance",
        json={
            "expected_version": current(client, path)["version"],
        },
    )
    assert response.status_code == 200


def start(client: TestClient, path: str) -> str:
    response = client.post(
        path + "/runs", json={"expected_version": current(client, path)["version"]}
    )
    assert response.status_code == 202
    return path + "/runs/" + response.json()["run_id"]


def items(client: TestClient, path: str) -> list[dict[str, Any]]:
    response = client.get(path)
    assert response.status_code == 200
    return response.json()["items"]


def observed(ref: str, occurred_at: str, **extra: Any) -> dict[str, Any]:
    return {
        "type": "note",
        "service": "checkout-api",
        "source": "Synthetic test",
        "summary": ref,
        "content": "Original <b>literal text</b>",
        "occurred_at": occurred_at,
        **extra,
    }


def test_persistent_scenario_and_queued_run_survive_restart(settings: Settings):
    with TestClient(create_app(settings, start_worker=False), base_url=BASE) as one:
        path, incident = demo(one)
        run_path = start(one, path)
        assert current(one, run_path)["status"] == "queued"
    with TestClient(create_app(settings), base_url=BASE) as two:
        assert two.get("health").json()["status"] == "ready"
        assert current(two, path)["id"] == incident["id"]
        deadline = monotonic() + 5
        result = current(two, run_path)
        while result["status"] in {"queued", "running"} and monotonic() < deadline:
            sleep(0.05)
            result = current(two, run_path)
        assert result["status"] == "completed", result
        assert [item["public_ref"] for item in result["snapshot"]["evidence"]] == ["E-001", "E-002"]
        assert result["provider"] == "mock"
        assert result["agents"][0]["output"]["hypotheses"][0]["status"] == "open"


def test_archive_and_filters_are_versioned(client: TestClient):
    path, original = demo(client)
    response = client.patch(
        path,
        json={
            "expected_version": original["version"],
            "severity": "SEV2",
            "title": "Synthetic checkout",
        },
    )
    assert response.status_code == 200
    incident = response.json()
    stale = client.patch(
        path, json={"expected_version": original["version"], "title": "Outdated write"}
    )
    assert stale.status_code == 409
    assert [
        item["id"] for item in items(client, "incidents?q=checkout&severity=SEV2&status=DETECTED")
    ] == [
        incident["id"],
    ]
    assert items(client, "incidents?q=checkout&severity=SEV2&status=MONITORING") == []
    archived = client.post(
        path + "/archive",
        json={
            "expected_version": incident["version"],
            "reason": "Synthetic case completed",
        },
    )
    assert archived.status_code == 200
    assert items(client, "incidents") == []
    assert items(client, "incidents?archived=true")[0]["id"] == incident["id"]
    response = client.patch(
        path, json={"expected_version": archived.json()["version"], "title": "Moved"}
    )
    assert response.json()["code"] == "archived_incident"


def test_evidence_import_is_atomic_scoped_and_originals_are_immutable(client: TestClient):
    path, _ = demo(client)
    other, _ = demo(client)
    foreign_id = items(client, other + "/evidence")[0]["id"]
    payload = [
        observed("later observation", "2025-01-02T00:00:00+02:00"),
        observed("earlier observation", "2025-01-01T04:00:00Z", supersedes_id=foreign_id),
    ]
    before = current(client, path)["version"]
    response = client.post(
        path + "/evidence/import", json={"expected_version": before, "items": payload}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "evidence_out_of_scope"
    assert current(client, path)["version"] == before
    assert len(items(client, path + "/evidence")) == 2
    assert client.get(path + "/evidence/" + foreign_id).status_code == 404

    original = client.post(
        path + "/evidence", json={**payload[0], "expected_version": before}
    ).json()
    revision = observed("earlier observation", "2025-01-01T04:00:00Z", supersedes_id=original["id"])
    response = client.post(path + "/evidence", json={**revision, "expected_version": before + 1})
    assert response.status_code == 201
    assert current(client, path + "/evidence/" + original["id"])["content"] == payload[0]["content"]
    assert response.json()["supersedes_id"] == original["id"]
    timeline = items(client, path + "/timeline")
    assert [event["description"] for event in timeline[:2]] == [
        "earlier observation",
        "later observation",
    ]
    assert timeline[1]["occurred_at"].startswith("2025-01-01T22:00:00")
    assert timeline[1]["recorded_at"] > timeline[1]["occurred_at"]


def test_analysis_uses_the_captured_evidence_and_retains_history(client: TestClient):
    path, _ = demo(client)
    first = start(client, path)
    advance(client, path)
    assert client.app.state.worker.work_once()
    old = current(client, first)
    assert old["status"] == "completed" and old["stale"]
    assert {item["public_ref"] for item in old["snapshot"]["evidence"]} == {"E-001", "E-002"}
    assert all(len(item["evidence_ids"]) <= 2 for item in old["trace"])
    assert current(client, path)["status"] == "DETECTED"
    advance(client, path)
    advance(client, path)
    second = start(client, path)
    assert client.app.state.worker.work_once()
    new = current(client, second)
    refs = {item["public_ref"]: item["id"] for item in new["snapshot"]["evidence"]}
    hypotheses = new["agents"][0]["output"]["hypotheses"]
    assert refs["E-007"] in hypotheses[0]["supporting_evidence_ids"]
    assert set(hypotheses[1]["contradicting_evidence_ids"]) == {refs["E-005"], refs["E-006"]}
    assert "E-009" not in refs and "E-011" not in refs
    assert current(client, first) == old
    assert not new["stale"]


def test_recovery_requires_an_operator_and_released_recovery_evidence(
    client: TestClient, settings: Settings
):
    path, _ = demo(client)

    def transition(from_status: str, to_status: str, *, refs: list[str] | None = None):
        return client.post(
            path + "/transitions",
            json={
                "expected_version": current(client, path)["version"],
                "from_status": from_status,
                "to_status": to_status,
                "reason": "Operator verified simulated observations",
                "evidence_ids": refs or [],
            },
        )

    assert transition("DETECTED", "RESOLVED").status_code == 409
    for left, right in zip(
        ["DETECTED", "TRIAGED", "INVESTIGATING", "MITIGATING"],
        ["TRIAGED", "INVESTIGATING", "MITIGATING", "MONITORING"],
        strict=True,
    ):
        assert transition(left, right).status_code == 200
    for _ in range(4):
        advance(client, path)
    before = {item["public_ref"]: item for item in items(client, path + "/evidence")}
    assert "E-010" in before and "E-011" not in before
    assert transition("MONITORING", "RESOLVED", refs=[before["E-010"]["id"]]).status_code == 422
    assert current(client, path)["status"] == "MONITORING"
    advance(client, path)
    after = {item["public_ref"]: item for item in items(client, path + "/evidence")}
    assert after["E-011"]["occurred_at"] > before["E-010"]["occurred_at"]
    accepted = transition("MONITORING", "RESOLVED", refs=[after["E-011"]["id"]])
    assert accepted.json()["status"] == "RESOLVED"
    with sqlite3.connect(settings.database) as conn:
        actor, reason = conn.execute(
            """SELECT actor, reason FROM audit WHERE event_type='incident.transitioned'
               ORDER BY occurred_at DESC LIMIT 1""",
        ).fetchone()
        assert actor == "Local operator" and "Operator verified" in reason


def test_double_start_idempotency_and_cancel_are_atomic(client: TestClient):
    path, incident = demo(client)
    body = {"expected_version": incident["version"]}

    def request(index: int):
        return client.post(path + "/runs", json=body, headers={"Idempotency-Key": f"retry-{index}"})

    with ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(request, range(4)))
    assert sorted(result.status_code for result in responses) == [202, 409, 409, 409]
    index = next(i for i, result in enumerate(responses) if result.status_code == 202)
    assert request(index).json() == responses[index].json()
    different = client.post(
        path + "/runs",
        json={"expected_version": incident["version"] + 1},
        headers={"Idempotency-Key": f"retry-{index}"},
    )
    assert different.json()["code"] == "idempotency_conflict"
    run_path = path + "/runs/" + responses[index].json()["run_id"]
    assert client.post(run_path + "/cancel").json()["status"] == "cancelled"
    assert client.post(run_path + "/cancel").json()["status"] == "cancelled"
    assert not client.app.state.worker.work_once()
    assert len(items(client, path + "/runs")) == 1


def test_expired_running_job_is_interrupted_without_replay(client: TestClient, settings: Settings):
    path, _ = demo(client)
    run_path = start(client, path)
    with sqlite3.connect(settings.database) as conn:
        conn.execute(
            "UPDATE runs SET status='running', lease_until='2000-01-01T00:00:00Z' WHERE id=?",
            (run_path.rsplit("/", 1)[-1],),
        )
    assert not client.app.state.worker.work_once()
    result = current(client, run_path)
    assert (result["status"], result["error_code"], result["trace"]) == (
        "interrupted",
        "lease_expired",
        [],
    )


def test_cancel_during_analysis_discards_late_output(client: TestClient):
    entered, resume = Event(), Event()
    path, _ = demo(client)
    run_path = start(client, path)

    class PausedProvider(MockProvider):
        def generate(self, role: Role, tools: SnapshotTools) -> dict[str, Any]:
            output = super().generate(role, tools)
            entered.set()
            assert resume.wait(3)
            return output

    worker = client.app.state.worker
    worker.provider = PausedProvider()
    with ThreadPoolExecutor(max_workers=1) as executor:
        job = executor.submit(worker.work_once)
        try:
            assert entered.wait(3)
            assert client.post(run_path + "/cancel").json()["status"] == "cancelled"
        finally:
            resume.set()
        assert job.result(timeout=3)
    result = current(client, run_path)
    assert result["status"] == "cancelled"
    assert result["agents"] == []
    assert [event["role"] for event in result["trace"]] == ["diagnostic"]


@pytest.mark.parametrize(
    "kind", ["cross_incident_reference", "cross_incident_tool", "unavailable_tool"]
)
def test_agent_policy_rejects_bad_outputs_and_tools(client: TestClient, kind: str):
    path, _ = demo(client)
    other_path, _ = demo(client)
    foreign_id = items(client, other_path + "/evidence")[0]["id"]

    class Probe(MockProvider):
        def generate(self, role: Role, tools: SnapshotTools) -> dict[str, Any]:
            if role == "diagnostic":
                if kind == "unavailable_tool":
                    tools.call("shell", {"untrusted": "test_marker_do_not_record"})
                if kind == "cross_incident_tool":
                    tools.call("get_evidence", {"evidence_id": foreign_id})
                result = super().generate(role, tools)
                result["hypotheses"][0]["supporting_evidence_ids"] = [foreign_id]
                return result
            return super().generate(role, tools)

    client.app.state.worker.provider = Probe()
    run_path = start(client, path)
    assert client.app.state.worker.work_once()
    result = current(client, run_path)
    assert result["status"] == "partial"
    assert result["agents"][0]["output"] is None
    assert (
        result["agents"][0]["error_code"]
        == {
            "cross_incident_reference": "invalid_evidence_reference",
            "cross_incident_tool": "evidence_out_of_scope",
            "unavailable_tool": "tool_not_allowed",
        }[kind]
    )
    assert foreign_id not in str(result) and "test_marker_do_not_record" not in str(result)


def test_tool_budget_stops_additional_calls(tmp_path: Path):
    config = Settings(database=tmp_path / "budget.sqlite3", tool_calls=1)
    app = create_app(config, start_worker=False)
    with TestClient(app, base_url=BASE) as client:
        path, _ = demo(client)
        run = start(client, path)
        assert app.state.worker.work_once()
        result = current(client, run)
        assert result["status"] == "budget_exceeded"
        assert len(result["trace"]) == 1
        assert result["agents"][0]["role"] == "diagnostic"


def test_http_boundary_rejects_non_local_and_oversized_writes(client: TestClient):
    path = "scenarios/checkout-degradation/start"
    assert client.post(path, headers={"Host": "invalid.example"}).status_code == 400
    assert client.post(path, headers={"Origin": "https://invalid.example"}).status_code == 403
    assert client.post(path, headers={"Origin": "http://127.0.0.1:8000"}).status_code == 403
    request = client.post(
        "incidents",
        headers={"Content-Type": "application/json"},
        content=b"x" * (MAX_BODY_BYTES + 1),
    )
    assert request.status_code == 413 and request.json()["request_id"]
    assert client.post("incidents", content="{}").status_code == 415
    assert client.post("incidents", json={"unknown_field": str(uuid4())}).status_code == 422
    assert items(client, "incidents") == []
