import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Self
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from .incidents import (
    SIMULATOR,
    append_evidence,
    audit,
    check_evidence_capacity,
    create_incident,
    incident_row,
    incident_view,
    mutable_incident,
)
from .schemas import EvidenceInput, EvidenceType, Impact, IncidentCreate, Input, Severity, ShortText
from .settings import ROOT
from .store import Problem, now


class FixtureEvidence(Input):
    ref: Annotated[str, Field(pattern=r"^E-[0-9]{3}$")]
    type: EvidenceType
    source: ShortText
    summary: str
    content: str
    minute: int


class Step(Input):
    title: ShortText
    minute: Annotated[int, Field(ge=0)]
    evidence: list[FixtureEvidence] = Field(min_length=1)


class Scenario(Input):
    slug: ShortText
    title: ShortText
    service: ShortText
    description: str
    severity: Severity
    impact: Impact
    steps: list[Step] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_release_order(self) -> Self:
        refs: set[str] = set()
        previous_minute = -1
        for step in self.steps:
            if step.minute <= previous_minute:
                raise ValueError("Scenario steps must progress in time.")
            previous_minute = step.minute
            for item in step.evidence:
                if item.ref in refs or item.minute > step.minute:
                    raise ValueError(
                        "Each evidence alias must be unique and released after occurrence."
                    )
                refs.add(item.ref)
        return self

    def public_view(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.description,
            "steps": [{"title": step.title, "minute": step.minute} for step in self.steps],
        }

    def start(self, conn: sqlite3.Connection) -> dict[str, Any]:
        anchor = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(
            minutes=self.steps[-1].minute,
        )
        incident_id = create_incident(
            conn,
            IncidentCreate(
                title=self.title,
                service=self.service,
                description=self.description,
                severity=self.severity,
                impact=self.impact,
                started_at=anchor,
            ),
            scenario_slug=self.slug,
        )
        self._release(conn, incident_id, 0, anchor, now())
        return incident_view(incident_row(conn, incident_id))

    def advance(
        self,
        conn: sqlite3.Connection,
        incident_id: str,
        expected_version: int,
    ) -> dict[str, Any]:
        current = mutable_incident(conn, incident_id, expected_version)
        if current["scenario_slug"] != self.slug:
            raise Problem(409, "not_scenario", "This incident has no checkout simulation.")
        next_step = current["scenario_step"] + 1
        if next_step >= len(self.steps):
            raise Problem(409, "scenario_complete", "All simulation evidence is available.")
        at = now()
        anchor = datetime.fromisoformat(current["scenario_started_at"])
        self._release(conn, incident_id, next_step, anchor, at)
        conn.execute(
            """UPDATE incidents SET scenario_step=?, version=version+1, updated_at=?
               WHERE id=?""",
            (next_step, at, incident_id),
        )
        audit(
            conn,
            incident_id,
            "scenario.advanced",
            incident_id,
            at,
            before={"step": next_step - 1},
            after={"step": next_step},
        )
        return incident_view(incident_row(conn, incident_id))

    def _release(
        self,
        conn: sqlite3.Connection,
        incident_id: str,
        step: int,
        anchor: datetime,
        at: str,
    ) -> None:
        items = self.steps[step].evidence
        check_evidence_capacity(conn, incident_id, len(items))
        for item in items:
            append_evidence(
                conn,
                incident_id,
                EvidenceInput(
                    type=item.type,
                    service=self.service,
                    source=item.source,
                    summary=item.summary,
                    content=item.content,
                    occurred_at=anchor + timedelta(minutes=item.minute),
                ),
                at,
                evidence_id=str(uuid5(UUID(incident_id), item.ref)),
                public_ref=item.ref,
                released_step=step,
            )
        audit(
            conn,
            incident_id,
            "scenario.evidence_released",
            incident_id,
            at,
            actor=SIMULATOR,
            after={"step": step, "count": len(items)},
        )


def load_checkout() -> Scenario:
    file = ROOT / "fixtures" / "scenarios" / "checkout-degradation.json"
    return Scenario.model_validate_json(file.read_bytes())
