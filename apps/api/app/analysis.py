from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from time import perf_counter
from typing import Annotated, Any, Literal, Protocol
from uuid import UUID

from pydantic import Field, ValidationError

from .schemas import ActionProposal, Coordination, Diagnosis, Hypothesis, Input

Role = Literal["diagnostic", "coordination"]
ROLES: tuple[Role, ...] = ("diagnostic", "coordination")
ROLE_TOOLS = {
    "diagnostic": {"list_evidence", "get_evidence"},
    "coordination": {"list_evidence", "get_evidence", "get_incident_snapshot"},
}
EVIDENCE_FIELDS = ("id", "public_ref", "type", "summary", "source", "occurred_at")


class AnalysisError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ListEvidence(Input):
    limit: Annotated[int, Field(ge=1, le=50, strict=True)] = 50
    cursor: Annotated[int, Field(ge=0, le=500, strict=True)] = 0
    scenario_only: bool = False


class GetEvidence(Input):
    evidence_id: UUID


@dataclass(frozen=True)
class ToolEvent:
    role: Role
    name: str
    args: dict[str, Any]
    evidence_ids: list[str]
    duration_ms: int
    error_code: str | None


class ToolBudget:
    def __init__(self, limit: int):
        self.remaining = limit

    def claim(self) -> None:
        if self.remaining == 0:
            raise AnalysisError("budget_exceeded")
        self.remaining -= 1


class SnapshotTools:
    def __init__(
        self,
        snapshot: dict[str, Any],
        role: Role,
        budget: ToolBudget,
        checkpoint: Callable[[], None],
        record: Callable[[ToolEvent], None],
    ):
        self.role = role
        self.budget = budget
        self.checkpoint = checkpoint
        self.record = record
        self._incident = snapshot["incident"]
        self._evidence = {item["id"]: item for item in snapshot["evidence"]}

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.checkpoint()
        self.budget.claim()
        started = perf_counter()
        safe_args: dict[str, Any] = {}
        ids: list[str] = []
        code = None
        try:
            if name not in ROLE_TOOLS[self.role]:
                raise AnalysisError("tool_not_allowed")
            if name == "list_evidence":
                query = ListEvidence.model_validate(args)
                safe_args = query.model_dump(mode="json")
                items = [
                    item
                    for item in self._evidence.values()
                    if not query.scenario_only or item["released_step"] is not None
                ]
                end = query.cursor + query.limit
                selected = items[query.cursor : end]
                ids = [item["id"] for item in selected]
                return {
                    "items": [{key: item[key] for key in EVIDENCE_FIELDS} for item in selected],
                    "next_cursor": end if end < len(items) else None,
                }
            if name == "get_evidence":
                identifier = str(GetEvidence.model_validate(args).evidence_id)
                if identifier not in self._evidence:
                    raise AnalysisError("evidence_out_of_scope")
                ids = [identifier]
                safe_args = {"evidence_id": identifier}
                return dict(self._evidence[identifier])
            Input.model_validate(args)
            return deepcopy(self._incident)
        except ValidationError as error:
            code = "invalid_tool_arguments"
            raise AnalysisError(code) from error
        except AnalysisError as error:
            code = error.code
            raise
        finally:
            self.record(
                ToolEvent(
                    self.role,
                    name if name in ROLE_TOOLS[self.role] else "unavailable",
                    safe_args,
                    ids,
                    int((perf_counter() - started) * 1000),
                    code,
                )
            )


class Provider(Protocol):
    def generate(self, role: Role, tools: SnapshotTools) -> dict[str, Any]: ...


def validate_output(
    role: Role,
    raw: dict[str, Any],
    allowed_ids: set[UUID],
) -> Diagnosis | Coordination:
    try:
        if role == "diagnostic":
            diagnosis = Diagnosis.model_validate(raw)
            referenced = {
                item
                for hypothesis in diagnosis.hypotheses
                for item in hypothesis.supporting_evidence_ids
                + hypothesis.contradicting_evidence_ids
            }
            if referenced <= allowed_ids:
                return diagnosis
        else:
            coordination = Coordination.model_validate(raw)
            if all(
                set(action.evidence_ids) <= allowed_ids for action in coordination.proposed_actions
            ):
                return coordination
    except ValidationError as error:
        raise AnalysisError("invalid_agent_output") from error
    raise AnalysisError("invalid_evidence_reference")


def scenario_refs(tools: SnapshotTools) -> dict[str, UUID]:
    result = tools.call("list_evidence", {"scenario_only": True})
    return {item["public_ref"]: UUID(item["id"]) for item in result["items"]}


def cite(refs: dict[str, UUID], *aliases: str) -> list[UUID]:
    return [refs[alias] for alias in aliases if alias in refs]


class MockProvider:
    def generate(self, role: Role, tools: SnapshotTools) -> dict[str, Any]:
        refs = scenario_refs(tools)
        output = (
            self._diagnose(refs, tools) if role == "diagnostic" else self._coordinate(refs, tools)
        )
        return output.model_dump(mode="json")

    def _diagnose(self, refs: dict[str, UUID], tools: SnapshotTools) -> Diagnosis:
        if not refs:
            return Diagnosis(
                hypotheses=[],
                evidence_gaps=["The checkout simulation rules have no matching observations."],
            )

        pool_wait = "E-004" in refs
        pool_config = False
        if "E-007" in refs:
            item = tools.call("get_evidence", {"evidence_id": str(refs["E-007"])})
            pool_config = "max_connections: 50 -> 5" in item["content"]
        conflicts = cite(refs, "E-005", "E-006")

        if pool_config:
            rationale = "The release reduced the pool limit, alongside acquisition timeouts and queue growth."
            next_test = (
                "Compare recovery telemetry with the pre-incident baseline and review the change."
            )
        elif pool_wait:
            rationale = (
                "The log shows a wait before database execution. The deployment is a timing clue."
            )
            next_test = "Compare pool limits before and after the deployment."
        else:
            rationale = (
                "Checkout latency and errors establish symptoms. Pool behavior is unmeasured."
            )
            next_test = "Inspect connection acquisition logs from the affected interval."

        pool = Hypothesis(
            title="Connection pool saturation",
            rationale=rationale,
            status="supported" if pool_wait else "open",
            confidence="high" if pool_config and pool_wait else "medium" if pool_wait else "low",
            supporting_evidence_ids=cite(refs, "E-004", "E-007", "E-008")
            if pool_config
            else cite(refs, "E-004"),
            contradicting_evidence_ids=[],
            missing_evidence=(
                (["Pool configuration diff"] if not pool_config else [])
                + (["Sustained recovery telemetry"] if "E-011" not in refs else [])
            ),
            next_test=next_test,
        )
        upstream = Hypothesis(
            title="Database or network bottleneck",
            rationale=(
                "Observed CPU and network probes weaken this explanation. Lock contention remains unmeasured."
                if conflicts
                else "Elevated checkout latency is compatible with a slower dependency."
            ),
            status="contradicted" if conflicts else "open",
            confidence="low",
            supporting_evidence_ids=[],
            contradicting_evidence_ids=conflicts,
            missing_evidence=["Database lock and query wait measurements"],
            next_test="Compare database query wait times with the connection acquisition window.",
        )
        return Diagnosis(
            hypotheses=[pool, upstream],
            evidence_gaps=[
                "The released observations do not verify customer count or regional scope."
            ],
        )

    def _coordinate(self, refs: dict[str, UUID], tools: SnapshotTools) -> Coordination:
        incident = tools.call("get_incident_snapshot", {})
        decisions = []
        if incident["impact"]["assessment"] != "confirmed":
            decisions.append("Confirm the impact estimate and identify its source.")
        if not refs:
            return Coordination(
                proposed_actions=[
                    ActionProposal(
                        title="Collect a baseline",
                        description="Assign someone to capture an impact observation.",
                        priority="normal",
                        evidence_ids=[],
                    ),
                ],
                open_decisions=decisions,
            )
        if "E-011" in refs:
            title = "Review recovery evidence"
            description = (
                "Assign an owner to verify the monitored baseline and decide whether to resolve."
            )
            links = cite(refs, "E-009", "E-010", "E-011")
        elif "E-007" in refs:
            title = "Review the pool configuration change"
            description = "Assign a Checkout owner to evaluate a simulated rollback and define recovery criteria."
            links = cite(refs, "E-004", "E-007", "E-008")
        else:
            title = "Assign a Checkout investigation owner"
            description = (
                "Ask the owner to compare checkout latency with connection acquisition waits."
            )
            links = cite(refs, "E-001", "E-002", "E-004")
        return Coordination(
            proposed_actions=[
                ActionProposal(
                    title=title, description=description, priority="high", evidence_ids=links
                ),
            ],
            open_decisions=decisions + ["Choose an owner for the next check."],
        )
