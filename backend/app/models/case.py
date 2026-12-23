"""Records added for documented improvement cases: outside references, per-attempt completion
submissions, revision feedback, draft communications and the case that ties them together."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, WorkspaceOwned, ws_args
from app.models.enums import CaseKind, CommunicationAudience, FeedbackDisposition, SubmissionDecision, db_enum
from app.models.identity import User


class ExternalReference(WorkspaceOwned, Base):
    """An observation held in another system. Stored as a reference only, never as a workflow record."""

    __tablename__ = "external_references"

    code: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300))
    source_system: Mapped[str] = mapped_column(String(200))
    observed_on: Mapped[date] = mapped_column(Date)
    area: Mapped[str] = mapped_column(String(200))
    original_note: Mapped[str] = mapped_column(Text)
    original_status: Mapped[str] = mapped_column(String(60), default="")
    missing_fields: Mapped[list[str]] = mapped_column(JSON, default=list)
    open_questions: Mapped[list[str]] = mapped_column(JSON, default=list)
    program_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    recorded_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        fks={"program_id": "programs", "department_id": "departments", "recorded_by_id": "users"},
    )


class ActionSubmission(WorkspaceOwned, Base):
    """One attempt to complete an action, with the reviewer's decision on that attempt."""

    __tablename__ = "action_submissions"

    action_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    attempt: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str] = mapped_column(Text)
    evidence_reference: Mapped[str | None] = mapped_column(String(300))
    submitted_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decision: Mapped[SubmissionDecision | None] = mapped_column(db_enum(SubmissionDecision, "submission_decision"))
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)

    submitted_by: Mapped[User] = relationship(
        primaryjoin="foreign(ActionSubmission.submitted_by_id) == User.id", viewonly=True, lazy="selectin"
    )
    reviewer: Mapped[User | None] = relationship(
        primaryjoin="foreign(ActionSubmission.reviewer_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("action_id", "attempt"),
        CheckConstraint(
            "decision IS NULL OR (reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL)", name="review_recorded"
        ),
        CheckConstraint("reviewer_id IS NULL OR reviewer_id <> submitted_by_id", name="independent_review"),
        CheckConstraint("decision <> 'returned' OR decision_reason IS NOT NULL", name="return_reason"),
        fks={"action_id": "actions", "submitted_by_id": "users", "reviewer_id": "users"},
    )


class RevisionFeedback(WorkspaceOwned, Base):
    """A stakeholder comment on one exact revision, and how it was answered."""

    __tablename__ = "revision_feedback"

    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    revision_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    review_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    reviewer_role: Mapped[str] = mapped_column(String(120))
    comment: Mapped[str] = mapped_column(Text)
    response: Mapped[str] = mapped_column(Text, default="")
    disposition: Mapped[FeedbackDisposition] = mapped_column(
        db_enum(FeedbackDisposition, "feedback_disposition"), default=FeedbackDisposition.OPEN
    )
    resulting_section: Mapped[str] = mapped_column(String(200), default="")
    resolved_revision_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    responded_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)

    reviewer: Mapped[User] = relationship(
        primaryjoin="foreign(RevisionFeedback.reviewer_id) == User.id", viewonly=True, lazy="selectin"
    )
    responded_by: Mapped[User | None] = relationship(
        primaryjoin="foreign(RevisionFeedback.responded_by_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        CheckConstraint(
            "disposition = 'open' OR (response <> '' AND responded_by_id IS NOT NULL AND responded_at IS NOT NULL)",
            name="answered",
        ),
        fks={
            "document_id": "documents",
            "revision_id": "document_revisions",
            "review_id": "review_requests",
            "reviewer_id": "users",
            "resolved_revision_id": "document_revisions",
            "responded_by_id": "users",
        },
    )


class Communication(WorkspaceOwned, Base):
    """A draft notice about a change. The application never sends it."""

    __tablename__ = "communications"

    change_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    audience: Mapped[CommunicationAudience] = mapped_column(db_enum(CommunicationAudience, "communication_audience"))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    updated_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer, default=1)

    updated_by: Mapped[User] = relationship(
        primaryjoin="foreign(Communication.updated_by_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("change_id", "audience"),
        fks={"change_id": "change_requests", "updated_by_id": "users"},
    )


class ImprovementCase(WorkspaceOwned, Base):
    """The program review page: one question, and the saved records that answer it."""

    __tablename__ = "improvement_cases"

    kind: Mapped[CaseKind] = mapped_column(db_enum(CaseKind, "case_kind"))
    title: Mapped[str] = mapped_column(String(300))
    gap: Mapped[str] = mapped_column(Text)
    objective: Mapped[str] = mapped_column(Text)
    recommendation: Mapped[str] = mapped_column(Text)
    decision_needed: Mapped[str] = mapped_column(Text)
    affected_teams: Mapped[list[str]] = mapped_column(JSON, default=list)
    program_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    external_reference_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    meeting_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    next_meeting_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    action_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    change_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    improvement_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "kind"),
        fks={
            "program_id": "programs",
            "department_id": "departments",
            "external_reference_id": "external_references",
            "meeting_id": "meetings",
            "next_meeting_id": "meetings",
            "action_id": "actions",
            "change_id": "change_requests",
            "document_id": "documents",
            "improvement_id": "improvements",
        },
    )
