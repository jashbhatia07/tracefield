from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Alias = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_-]{1,47}$")]
Paise = Annotated[int, Field(strict=True, ge=0, le=9_000_000_000_000)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Transaction(Record):
    eventId: Alias
    referenceAlias: Alias
    occurredAt: AwareDatetime
    receivedAt: AwareDatetime
    fromAlias: Alias
    toAlias: Alias
    amountPaise: Paise
    rail: Literal["upi_demo", "imps_demo", "neft_demo", "cash_demo"]
    kind: Literal["payment", "reversal"]
    reversesEventId: Alias | None
    datasetVersion: Alias

    @model_validator(mode="after")
    def validate_event(self):
        if self.amountPaise == 0 or self.receivedAt < self.occurredAt:
            raise ValueError("Expected positive paise and receipt at or after occurrence")
        if (self.kind == "reversal") != (self.reversesEventId is not None):
            raise ValueError("Only reversals have a linked event")
        return self

    @property
    def order(self) -> tuple[datetime, str]:
        return self.occurredAt, self.eventId


class Complaint(Record):
    caseId: Alias
    referenceAlias: Alias
    openedAt: AwareDatetime
    analystAlias: Alias


class TraceQuery(Record):
    caseId: Alias
    asOf: AwareDatetime
    horizonMinutes: int = Field(ge=1, le=28_800)
    maxHops: int = Field(ge=0, le=8)


class TraceEdge(Record):
    eventId: Alias
    hop: int
    parentEventIds: list[Alias]
    relation: Literal["seed", "temporally_connected", "reversal"]
    attributedPaiseMin: Paise
    attributedPaiseMax: Paise
    limitReason: str | None


class TraceResult(Record):
    runId: str
    datasetVersion: Alias
    query: TraceQuery
    algorithmVersion: str
    nodes: list[Alias]
    edges: list[TraceEdge]
    limits: list[str]
    truncated: bool


class AnalystEvent(Record):
    auditId: str
    caseId: Alias
    traceRunId: str
    timestamp: AwareDatetime
    type: Literal["trace_run", "alert_review", "draft_verify", "review_override"]
    actorAlias: Alias
    previousRevision: int
    decision: str
    rationale: str
    evidenceIds: list[Alias]


class DraftStatement(Record):
    statementId: str
    kind: Literal["ledger_fact", "inference", "review_note"]
    factId: str | None
    evidenceIds: list[Alias]
    text: str
    status: Literal["verified", "rejected", "needs_review"]
    reasons: list[str]
