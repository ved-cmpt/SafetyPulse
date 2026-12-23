from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.enums import CaseKind, CommunicationAudience, FeedbackDisposition
from app.schemas.common import ORM, LongText, ProgramRef, RequiredText, ShortText, UserRef


class FeedbackIn(BaseModel):
    comment: RequiredText


class FeedbackResponseIn(BaseModel):
    expected_version: int | None = None
    response: RequiredText
    disposition: FeedbackDisposition
    resulting_section: str = Field(default="", max_length=200)
    resolved_revision_id: uuid.UUID | None = None


class FeedbackOut(BaseModel):
    id: uuid.UUID
    revision_id: uuid.UUID
    revision_label: str
    reviewer: UserRef
    reviewer_role: str
    comment: str
    response: str
    disposition: FeedbackDisposition
    resulting_section: str
    resolved_revision_id: uuid.UUID | None
    resolved_revision_label: str | None
    responded_by: UserRef | None
    responded_at: datetime | None
    created_at: datetime
    version: int


class CommunicationIn(BaseModel):
    expected_version: int | None = None
    subject: ShortText
    body: LongText


class CommunicationOut(ORM):
    id: uuid.UUID
    audience: CommunicationAudience
    subject: str
    body: str
    updated_by: UserRef
    updated_at: datetime
    version: int


class CaseOut(BaseModel):
    id: uuid.UUID
    kind: CaseKind
    title: str
    program: ProgramRef
    link: str


class StageFact(BaseModel):
    label: str
    value: str


class CaseStage(BaseModel):
    """One stage of the case. When the persona may not open the record, only its name and the reason are given."""

    key: str
    title: str
    code: str | None = None
    link: str | None = None
    restricted: bool = False
    status: str | None = None
    status_kind: str | None = None
    record_date: date | None = None
    decision: str = ""
    evidence: str = ""
    review: str = ""
    next_step: str = ""
    blocked: list[str] = []
    facts: list[StageFact] = []


class CaseStep(BaseModel):
    key: str
    title: str
    detail: str
    persona: UserRef | None
    code: str
    link: str
    done: bool
    blocked: str | None = None


class CaseMeasure(BaseModel):
    code: str
    name: str
    definition: str
    baseline_display: str
    baseline_numerator: int | None
    baseline_denominator: int | None
    baseline_period: str
    baseline_source: str
    target_display: str
    follow_up_period: str
    result_display: str | None
    result_numerator: int | None
    result_denominator: int | None
    result_source: str | None
    outcome: str
    pending: bool
    limits: str


class CaseSummary(BaseModel):
    id: uuid.UUID
    kind: CaseKind
    title: str
    program: ProgramRef
    as_of: datetime
    gap: str | None
    objective: str
    recommendation: str | None
    decision_needed: str | None
    affected_teams: list[str]
    original_note: str | None = None
    original_status: str | None = None
    missing_fields: list[str] = []
    open_questions: list[str] = []
    stages: list[CaseStage]
    steps: list[CaseStep]
    measure: CaseMeasure | None
    restricted_records: int
    other_case: CaseOut | None = None
    document_id: uuid.UUID | None = None
    meeting_id: uuid.UUID | None = None
    change_id: uuid.UUID | None = None


class QueueItem(BaseModel):
    record_id: uuid.UUID
    code: str
    kind: str
    title: str
    owner: str
    due_date: date | None
    status: str
    flags: list[str]
    detail: str
    link: str


class ReviewQueue(BaseModel):
    as_of: date
    items: list[QueueItem]
    total_records: int
    counts: dict[str, int]
    note: str
