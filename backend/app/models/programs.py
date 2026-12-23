from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, WorkspaceOwned, ws_args
from app.models.enums import (
    EvidenceDecision,
    ObligationSourceType,
    OccurrenceStatus,
    Priority,
    ProgramCategory,
    ProgramReviewDecision,
    ProgramStatus,
    Recurrence,
    db_enum,
)
from app.models.identity import Department, User


class Program(WorkspaceOwned, Base):
    __tablename__ = "programs"

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[ProgramCategory] = mapped_column(db_enum(ProgramCategory, "program_category"))
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    sponsor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    start_date: Mapped[date | None] = mapped_column(Date)
    review_frequency_months: Mapped[int] = mapped_column(Integer, default=12)
    next_review_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[ProgramStatus] = mapped_column(db_enum(ProgramStatus, "program_status"), default=ProgramStatus.DRAFT)
    success_measures: Mapped[str] = mapped_column(Text, default="")
    archive_reason: Mapped[str | None] = mapped_column(Text)
    activated_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activation_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)

    department: Mapped[Department] = relationship(
        primaryjoin="foreign(Program.department_id) == Department.id", viewonly=True, lazy="selectin"
    )
    owner: Mapped[User | None] = relationship(
        primaryjoin="foreign(Program.owner_id) == User.id", viewonly=True, lazy="selectin"
    )
    sponsor: Mapped[User | None] = relationship(
        primaryjoin="foreign(Program.sponsor_id) == User.id", viewonly=True, lazy="selectin"
    )
    activated_by: Mapped[User | None] = relationship(
        primaryjoin="foreign(Program.activated_by_id) == User.id", viewonly=True, lazy="selectin"
    )
    objectives: Mapped[list[ProgramObjective]] = relationship(
        primaryjoin="foreign(ProgramObjective.program_id) == Program.id",
        viewonly=True,
        lazy="selectin",
        order_by="ProgramObjective.sort_order",
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint("review_frequency_months BETWEEN 1 AND 60", name="review_frequency"),
        CheckConstraint("status <> 'archived' OR archive_reason IS NOT NULL", name="archive_reason"),
        Index("ix_programs_ws_dept_status", "workspace_id", "department_id", "status"),
        Index("ix_programs_owner", "owner_id"),
        fks={
            "department_id": "departments",
            "owner_id": "users",
            "sponsor_id": "users",
            "created_by_id": "users",
            "activated_by_id": "users",
        },
    )


class ProgramObjective(WorkspaceOwned, Base):
    __tablename__ = "program_objectives"

    program_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    title: Mapped[str] = mapped_column(String(300))
    measure: Mapped[str] = mapped_column(Text, default="")
    target: Mapped[str] = mapped_column(String(200), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = ws_args(fks={"program_id": "programs"})


class ProgramReview(WorkspaceOwned, Base):
    """Historical program review cycle. Never overwritten; each cycle is a new row."""

    __tablename__ = "program_reviews"

    program_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    code: Mapped[str] = mapped_column(String(24))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    progress_summary: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text, default="")
    gaps: Mapped[str] = mapped_column(Text, default="")
    recommendations: Mapped[str] = mapped_column(Text, default="")
    next_review_date: Mapped[date] = mapped_column(Date)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    decision: Mapped[ProgramReviewDecision] = mapped_column(db_enum(ProgramReviewDecision, "program_review_decision"))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    reviewer: Mapped[User] = relationship(
        primaryjoin="foreign(ProgramReview.reviewer_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint("period_end >= period_start", name="period_order"),
        fks={"program_id": "programs", "reviewer_id": "users"},
    )


class Obligation(WorkspaceOwned, Base):
    """Fictional internal obligation (never a real statutory requirement)."""

    __tablename__ = "obligations"

    code: Mapped[str] = mapped_column(String(20))
    program_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[ObligationSourceType] = mapped_column(db_enum(ObligationSourceType, "obligation_source_type"))
    source_reference: Mapped[str] = mapped_column(String(300), default="")
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    recurrence: Mapped[Recurrence] = mapped_column(db_enum(Recurrence, "recurrence"))
    custom_interval_months: Mapped[int | None] = mapped_column(Integer)
    first_due_date: Mapped[date] = mapped_column(Date)
    required_evidence: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[Priority] = mapped_column(db_enum(Priority, "priority"), default=Priority.MEDIUM)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer, default=1)

    program: Mapped[Program] = relationship(
        primaryjoin="foreign(Obligation.program_id) == Program.id", viewonly=True, lazy="selectin"
    )
    owner: Mapped[User] = relationship(
        primaryjoin="foreign(Obligation.owner_id) == User.id", viewonly=True, lazy="selectin"
    )
    reviewer: Mapped[User] = relationship(
        primaryjoin="foreign(Obligation.reviewer_id) == User.id", viewonly=True, lazy="selectin"
    )
    department: Mapped[Department] = relationship(
        primaryjoin="foreign(Obligation.department_id) == Department.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint(
            "(recurrence = 'custom' AND custom_interval_months BETWEEN 1 AND 36) "
            "OR (recurrence <> 'custom' AND custom_interval_months IS NULL)",
            name="custom_interval",
        ),
        CheckConstraint("owner_id <> reviewer_id", name="independent_reviewer"),
        Index("ix_obligations_ws_dept", "workspace_id", "department_id"),
        Index("ix_obligations_program", "program_id"),
        fks={
            "program_id": "programs",
            "owner_id": "users",
            "reviewer_id": "users",
            "department_id": "departments",
            "created_by_id": "users",
        },
    )


class ObligationOccurrence(WorkspaceOwned, Base):
    """One due instance of an obligation. Unique per (obligation, due_date) and (obligation, sequence)."""

    __tablename__ = "obligation_occurrences"

    obligation_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    code: Mapped[str] = mapped_column(String(32))
    sequence: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[OccurrenceStatus] = mapped_column(
        db_enum(OccurrenceStatus, "occurrence_status"), default=OccurrenceStatus.NOT_STARTED
    )
    # denormalised for scoped filtering/indexing; kept equal to the obligation's department
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    program_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    closed_reason: Mapped[str | None] = mapped_column(Text)
    closed_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer, default=1)

    obligation: Mapped[Obligation] = relationship(
        primaryjoin="foreign(ObligationOccurrence.obligation_id) == Obligation.id",
        viewonly=True,
        lazy="selectin",
    )
    reviewer: Mapped[User] = relationship(
        primaryjoin="foreign(ObligationOccurrence.reviewer_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        UniqueConstraint("obligation_id", "due_date"),
        UniqueConstraint("obligation_id", "sequence"),
        CheckConstraint("status NOT IN ('waived','canceled') OR closed_reason IS NOT NULL", name="closure_reason"),
        CheckConstraint("status <> 'accepted' OR accepted_at IS NOT NULL", name="accepted_at"),
        Index("ix_occurrences_ws_dept_status_due", "workspace_id", "department_id", "status", "due_date"),
        Index("ix_occurrences_program", "program_id"),
        fks={
            "obligation_id": "obligations",
            "department_id": "departments",
            "program_id": "programs",
            "reviewer_id": "users",
            "accepted_by_id": "users",
            "closed_by_id": "users",
        },
    )


class EvidenceSubmission(WorkspaceOwned, Base):
    """Evidence history for an occurrence. Earlier submissions are preserved after a return."""

    __tablename__ = "evidence_submissions"

    occurrence_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    summary: Mapped[str] = mapped_column(Text)
    reference: Mapped[str] = mapped_column(String(300))
    notes: Mapped[str] = mapped_column(Text, default="")
    submitted_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decision: Mapped[EvidenceDecision] = mapped_column(
        db_enum(EvidenceDecision, "evidence_decision"), default=EvidenceDecision.PENDING
    )
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)

    submitted_by: Mapped[User] = relationship(
        primaryjoin="foreign(EvidenceSubmission.submitted_by_id) == User.id", viewonly=True, lazy="selectin"
    )
    decided_by: Mapped[User | None] = relationship(
        primaryjoin="foreign(EvidenceSubmission.decided_by_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        CheckConstraint("decided_by_id IS NULL OR decided_by_id <> submitted_by_id", name="independent_decision"),
        CheckConstraint("decision <> 'returned' OR decision_reason IS NOT NULL", name="return_reason"),
        fks={
            "occurrence_id": "obligation_occurrences",
            "submitted_by_id": "users",
            "decided_by_id": "users",
        },
    )
