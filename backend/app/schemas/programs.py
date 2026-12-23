from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.enums import (
    EvidenceDecision,
    ObligationSourceType,
    OccurrenceStatus,
    Priority,
    ProgramCategory,
    ProgramReviewDecision,
    ProgramStatus,
    Recurrence,
)
from app.schemas.common import (
    ORM,
    DeptRef,
    LongText,
    OptShortText,
    ProgramRef,
    RequiredText,
    ShortText,
    TransitionBase,
    UserRef,
)


class ObjectiveIn(BaseModel):
    title: ShortText
    measure: LongText = ""
    target: OptShortText = ""


class ObjectiveOut(ORM):
    id: uuid.UUID
    title: str
    measure: str
    target: str
    sort_order: int


class ProgramCreate(BaseModel):
    name: ShortText
    description: LongText = ""
    category: ProgramCategory
    department_id: uuid.UUID
    owner_id: uuid.UUID | None = None
    sponsor_id: uuid.UUID | None = None
    start_date: date | None = None
    review_frequency_months: int = Field(default=12, ge=1, le=60)
    next_review_date: date | None = None
    success_measures: LongText = ""
    objectives: list[ObjectiveIn] = Field(default_factory=list, max_length=20)


class ProgramUpdate(BaseModel):
    expected_version: int
    name: ShortText | None = None
    description: LongText | None = None
    category: ProgramCategory | None = None
    owner_id: uuid.UUID | None = None
    sponsor_id: uuid.UUID | None = None
    start_date: date | None = None
    review_frequency_months: int | None = Field(default=None, ge=1, le=60)
    next_review_date: date | None = None
    success_measures: LongText | None = None
    objectives: list[ObjectiveIn] | None = Field(default=None, max_length=20)


class ProgramTransition(TransitionBase):
    transfer_to_program_id: uuid.UUID | None = Field(
        default=None, description="archive: move open obligations/actions to this program"
    )


class ProgramOut(ORM):
    id: uuid.UUID
    code: str
    name: str
    description: str
    category: ProgramCategory
    department: DeptRef
    owner: UserRef | None
    sponsor: UserRef | None
    start_date: date | None
    review_frequency_months: int
    next_review_date: date | None
    status: ProgramStatus
    success_measures: str
    archive_reason: str | None
    activated_at: datetime | None
    activated_by: UserRef | None = None
    activation_requested_at: datetime | None
    objectives: list[ObjectiveOut]
    version: int
    created_at: datetime
    updated_at: datetime
    review_overdue: bool = False
    open_obligations: int = 0
    open_actions: int = 0


class ProgramReviewIn(BaseModel):
    period_start: date
    period_end: date
    progress_summary: RequiredText
    evidence: LongText = ""
    gaps: LongText = ""
    recommendations: LongText = ""
    next_review_date: date
    decision: ProgramReviewDecision
    expected_version: int | None = None


class ProgramReviewOut(ORM):
    id: uuid.UUID
    code: str
    program_id: uuid.UUID
    period_start: date
    period_end: date
    progress_summary: str
    evidence: str
    gaps: str
    recommendations: str
    next_review_date: date
    reviewer: UserRef
    decision: ProgramReviewDecision
    reviewed_at: datetime


class ObligationCreate(BaseModel):
    program_id: uuid.UUID
    title: ShortText
    description: LongText = ""
    source_type: ObligationSourceType
    source_reference: OptShortText = ""
    owner_id: uuid.UUID
    reviewer_id: uuid.UUID
    recurrence: Recurrence
    custom_interval_months: int | None = Field(default=None, ge=1, le=36)
    first_due_date: date
    required_evidence: LongText = ""
    priority: Priority = Priority.MEDIUM


class ObligationUpdate(BaseModel):
    expected_version: int
    title: ShortText | None = None
    description: LongText | None = None
    source_reference: OptShortText | None = None
    owner_id: uuid.UUID | None = None
    reviewer_id: uuid.UUID | None = None
    required_evidence: LongText | None = None
    priority: Priority | None = None
    is_active: bool | None = None


class ObligationOut(ORM):
    id: uuid.UUID
    code: str
    program: ProgramRef
    title: str
    description: str
    source_type: ObligationSourceType
    source_reference: str
    owner: UserRef
    reviewer: UserRef
    department: DeptRef
    recurrence: Recurrence
    custom_interval_months: int | None
    first_due_date: date
    required_evidence: str
    priority: Priority
    is_active: bool
    version: int
    created_at: datetime
    next_due_date: date | None = None
    open_occurrences: int = 0
    overdue_occurrences: int = 0


class EvidenceIn(BaseModel):
    summary: RequiredText
    reference: ShortText
    notes: LongText = ""
    expected_version: int | None = None


class EvidenceOut(ORM):
    id: uuid.UUID
    summary: str
    reference: str
    notes: str
    submitted_by: UserRef
    submitted_at: datetime
    decision: EvidenceDecision
    decided_by: UserRef | None
    decided_at: datetime | None
    decision_reason: str | None


class OccurrenceTransition(TransitionBase):
    pass


class ObligationBrief(ORM):
    id: uuid.UUID
    code: str
    title: str
    priority: Priority
    recurrence: Recurrence
    required_evidence: str
    owner: UserRef
    program: ProgramRef
    department: DeptRef
    source_type: ObligationSourceType


class OccurrenceOut(ORM):
    id: uuid.UUID
    code: str
    sequence: int
    due_date: date
    status: OccurrenceStatus
    obligation: ObligationBrief
    reviewer: UserRef
    accepted_at: datetime | None
    closed_reason: str | None
    version: int
    is_overdue: bool = False
    accepted_on_time: bool | None = None
    days_until_due: int | None = None


class OccurrenceDetail(OccurrenceOut):
    evidence: list[EvidenceOut] = []
