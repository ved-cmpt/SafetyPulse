from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import (
    AssignmentKind,
    Classification,
    DocumentStatus,
    DocumentType,
    ReviewDecisionType,
    ReviewStatus,
    ReviewTargetType,
    RevisionStatus,
)
from app.schemas.common import (
    ORM,
    DeptRef,
    LongText,
    OptShortText,
    ProgramRef,
    ShortText,
    TransitionBase,
    UserRef,
)


class DocumentCreate(BaseModel):
    title: ShortText
    doc_type: DocumentType
    program_id: uuid.UUID | None = None
    department_id: uuid.UUID
    owner_id: uuid.UUID
    classification: Classification = Classification.DEMO_INTERNAL
    review_interval_months: int = Field(default=12, ge=1, le=60)
    requires_manager_signoff: bool = True
    body_markdown: LongText = Field(min_length=1)
    change_summary: OptShortText = "Initial draft"


class RevisionCreate(BaseModel):
    change_summary: ShortText
    body_markdown: LongText | None = Field(default=None, description="Defaults to the effective revision's text")


class RevisionUpdate(BaseModel):
    expected_version: int
    body_markdown: LongText | None = Field(default=None, min_length=1)
    change_summary: ShortText | None = None


class RevisionTransition(TransitionBase):
    reviewer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    consulted_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    final_approver_id: uuid.UUID | None = None
    due_date: date | None = None
    message: LongText = ""


class DocumentTransition(TransitionBase):
    pass


class RevisionSummary(ORM):
    id: uuid.UUID
    revision_number: int
    version_label: str
    change_summary: str
    content_hash: str
    status: RevisionStatus
    editor: UserRef
    submitted_at: datetime | None
    approved_at: datetime | None
    published_at: datetime | None
    effective_date: date | None
    superseded_at: datetime | None
    supersedes_id: uuid.UUID | None
    withdrawn_reason: str | None
    version: int
    created_at: datetime
    updated_at: datetime


class RevisionOut(RevisionSummary):
    document_id: uuid.UUID
    body_markdown: str
    published_by: UserRef | None


class DocumentOut(ORM):
    id: uuid.UUID
    code: str
    title: str
    doc_type: DocumentType
    program: ProgramRef | None
    department: DeptRef
    owner: UserRef
    classification: Classification
    review_interval_months: int
    next_review_date: date | None
    status: DocumentStatus
    requires_manager_signoff: bool
    archive_reason: str | None
    version: int
    created_at: datetime
    effective_revision: RevisionSummary | None = None
    open_revision: RevisionSummary | None = None
    review_due_soon: bool = False


class DocumentDetail(DocumentOut):
    revisions: list[RevisionSummary] = []


class DiffLine(BaseModel):
    kind: str  # equal | insert | delete
    old_number: int | None
    new_number: int | None
    text: str


class DiffOut(BaseModel):
    document_id: uuid.UUID
    from_version: str
    to_version: str
    from_status: RevisionStatus
    to_status: RevisionStatus
    added: int
    removed: int
    lines: list[DiffLine]


# ---- reviews -------------------------------------------------------------------------
class ReviewCreate(BaseModel):
    target_type: ReviewTargetType
    target_id: uuid.UUID
    reviewer_ids: list[uuid.UUID] = Field(min_length=1, max_length=8)
    consulted_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    final_approver_id: uuid.UUID | None = None
    due_date: date
    message: LongText = ""


class ReviewDecisionIn(BaseModel):
    decision: ReviewDecisionType
    comment: LongText = ""
    content_hash: str = Field(min_length=64, max_length=64, description="Hash of the content that was reviewed")
    expected_version: int | None = None


class ReviewCommentIn(BaseModel):
    body: LongText = Field(min_length=1)


class ReviewTransition(TransitionBase):
    pass


class AssignmentOut(ORM):
    id: uuid.UUID
    reviewer: UserRef
    kind: AssignmentKind


class DecisionOut(ORM):
    id: uuid.UUID
    assignment_id: uuid.UUID
    reviewer: UserRef
    decision: ReviewDecisionType
    comment: str
    content_hash: str
    decided_at: datetime


class CommentOut(ORM):
    id: uuid.UUID
    author: UserRef
    body: str
    created_at: datetime


class ReviewTarget(BaseModel):
    type: ReviewTargetType
    id: uuid.UUID
    label: str
    link: str
    record_code: str
    record_id: uuid.UUID
    current_hash: str
    is_stale: bool


class ReviewOut(ORM):
    id: uuid.UUID
    code: str
    title: str
    target_type: ReviewTargetType
    document_revision_id: uuid.UUID | None
    change_version_id: uuid.UUID | None
    target_content_hash: str
    round_number: int
    requester: UserRef
    author: UserRef
    department_id: uuid.UUID
    due_date: date
    status: ReviewStatus
    message: str
    cancel_reason: str | None
    completed_at: datetime | None
    created_at: datetime
    version: int
    assignments: list[AssignmentOut]
    decisions: list[DecisionOut]
    is_overdue: bool = False
    my_assignment_kind: AssignmentKind | None = None
    my_decision: ReviewDecisionType | None = None
    awaiting_me: bool = False


class ReviewDetail(ReviewOut):
    target: ReviewTarget | None = None
    comments: list[CommentOut] = []
    previous_rounds: list[ReviewOut] = []
    document_revision: RevisionOut | None = None
    previous_effective: RevisionOut | None = None
    change_version: Any | None = None  # ChangeVersionOut (declared in schemas.work)
