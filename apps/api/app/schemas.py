from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Severity = Literal["UNKNOWN", "SEV1", "SEV2", "SEV3", "SEV4"]
Status = Literal[
    "DETECTED",
    "TRIAGED",
    "INVESTIGATING",
    "MITIGATING",
    "MONITORING",
    "RESOLVED",
    "REVIEW",
    "CLOSED",
]
EvidenceType = Literal[
    "alert", "metric", "deployment", "log", "statement", "config", "recovery", "note"
]
EventType = Literal["observation", "decision", "handoff"]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Summary = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Version = Annotated[int, Field(strict=True, ge=1)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Impact(Input):
    assessment: Literal["unknown", "preliminary", "confirmed"] = "unknown"
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    region: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    source: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    affected_users: Annotated[int, Field(strict=True, ge=0)] | None = None
    affected_transactions: Annotated[int, Field(strict=True, ge=0)] | None = None

    @model_validator(mode="after")
    def confirmed_impact_requires_source(self) -> Self:
        if self.assessment == "confirmed" and not (self.summary and self.source):
            raise ValueError("Confirmed impact needs a description and a source.")
        return self


class IncidentCreate(Input):
    title: ShortText
    service: ShortText
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ""
    severity: Severity = "UNKNOWN"
    impact: Impact = Field(default_factory=Impact)
    started_at: AwareDatetime


class Versioned(Input):
    expected_version: Version


class IncidentPatch(Versioned):
    title: ShortText | None = None
    service: ShortText | None = None
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None
    ) = None
    severity: Severity | None = None
    impact: Impact | None = None
    started_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        fields = self.model_fields_set - {"expected_version"}
        if not fields or any(getattr(self, field) is None for field in fields):
            raise ValueError("Supply at least one metadata field. Metadata fields cannot be null.")
        return self


class Transition(Versioned):
    from_status: Status
    to_status: Status
    reason: Reason
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=10)


class Archive(Versioned):
    reason: Reason


class EvidenceInput(Input):
    type: EvidenceType
    source: ShortText
    service: ShortText
    summary: Summary
    content: Annotated[str, Field(min_length=1, max_length=16384)]
    occurred_at: AwareDatetime
    supersedes_id: UUID | None = None

    @field_validator("content")
    @classmethod
    def size_in_bytes(cls, value: str) -> str:
        if not value.strip() or len(value.encode("utf-8")) > 16 * 1024:
            raise ValueError("Evidence content must contain text and fit in 16 KiB.")
        return value


class EvidenceCreate(Versioned, EvidenceInput):
    pass


class EvidenceImport(Versioned):
    items: list[EvidenceInput] = Field(min_length=1, max_length=500)


class TimelineCreate(Versioned):
    type: EventType
    source: ShortText
    description: Reason
    occurred_at: AwareDatetime
    evidence_id: UUID | None = None


class RunCreate(Versioned):
    kind: Literal["analysis"] = "analysis"


class Hypothesis(Input):
    title: ShortText
    rationale: Reason
    status: Literal["open", "supported", "contradicted"]
    confidence: Literal["low", "medium", "high"]
    supporting_evidence_ids: list[UUID] = Field(max_length=10)
    contradicting_evidence_ids: list[UUID] = Field(max_length=10)
    missing_evidence: list[Summary] = Field(max_length=10)
    next_test: Reason

    @model_validator(mode="after")
    def validate_claim(self) -> Self:
        if not self.supporting_evidence_ids and (
            self.confidence != "low" or self.status == "supported"
        ):
            raise ValueError("An unsupported hypothesis must remain low confidence.")
        if self.status == "contradicted" and not self.contradicting_evidence_ids:
            raise ValueError("A contradicted hypothesis needs conflicting evidence.")
        if set(self.supporting_evidence_ids).intersection(self.contradicting_evidence_ids):
            raise ValueError("Supporting and contradicting references must be distinct.")
        return self


class Diagnosis(Input):
    schema_version: Literal["1.0"] = "1.0"
    hypotheses: list[Hypothesis] = Field(max_length=6)
    evidence_gaps: list[Summary] = Field(max_length=10)


class ActionProposal(Input):
    title: ShortText
    description: Reason
    priority: Literal["normal", "high"]
    evidence_ids: list[UUID] = Field(max_length=10)


class Coordination(Input):
    schema_version: Literal["1.0"] = "1.0"
    proposed_actions: list[ActionProposal] = Field(max_length=10)
    open_decisions: list[Summary] = Field(max_length=10)
