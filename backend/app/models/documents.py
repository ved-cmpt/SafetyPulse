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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, WorkspaceOwned, ws_args
from app.models.enums import (
    AssignmentKind,
    Classification,
    DocumentStatus,
    DocumentType,
    ReviewDecisionType,
    ReviewStatus,
    ReviewTargetType,
    RevisionStatus,
    db_enum,
)
from app.models.identity import Department, User
from app.models.programs import Program


class Document(WorkspaceOwned, Base):
    __tablename__ = "documents"

    code: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(300))
    doc_type: Mapped[DocumentType] = mapped_column(db_enum(DocumentType, "document_type"))
    program_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    classification: Mapped[Classification] = mapped_column(
        db_enum(Classification, "classification"), default=Classification.DEMO_INTERNAL
    )
    review_interval_months: Mapped[int] = mapped_column(Integer, default=12)
    next_review_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[DocumentStatus] = mapped_column(
        db_enum(DocumentStatus, "document_status"), default=DocumentStatus.DRAFT
    )
    requires_manager_signoff: Mapped[bool] = mapped_column(Boolean, default=True)
    archive_reason: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer, default=1)

    owner: Mapped[User] = relationship(
        primaryjoin="foreign(Document.owner_id) == User.id", viewonly=True, lazy="selectin"
    )
    department: Mapped[Department] = relationship(
        primaryjoin="foreign(Document.department_id) == Department.id", viewonly=True, lazy="selectin"
    )
    program: Mapped[Program | None] = relationship(
        primaryjoin="foreign(Document.program_id) == Program.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint("review_interval_months BETWEEN 1 AND 60", name="review_interval"),
        CheckConstraint("status <> 'archived' OR archive_reason IS NOT NULL", name="archive_reason"),
        Index("ix_documents_ws_dept_status", "workspace_id", "department_id", "status"),
        Index("ix_documents_program", "program_id"),
        fks={
            "program_id": "programs",
            "department_id": "departments",
            "owner_id": "users",
            "created_by_id": "users",
        },
    )


class DocumentRevision(WorkspaceOwned, Base):
    """A revision's content is immutable once submitted (enforced by a database trigger)."""

    __tablename__ = "document_revisions"

    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    revision_number: Mapped[int] = mapped_column(Integer)
    version_label: Mapped[str] = mapped_column(String(20))
    body_markdown: Mapped[str] = mapped_column(Text)
    change_summary: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[RevisionStatus] = mapped_column(
        db_enum(RevisionStatus, "revision_status"), default=RevisionStatus.DRAFT
    )
    editor_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    effective_date: Mapped[date | None] = mapped_column(Date)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    withdrawn_reason: Mapped[str | None] = mapped_column(Text)
    change_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer, default=1)

    editor: Mapped[User] = relationship(
        primaryjoin="foreign(DocumentRevision.editor_id) == User.id", viewonly=True, lazy="selectin"
    )
    published_by: Mapped[User | None] = relationship(
        primaryjoin="foreign(DocumentRevision.published_by_id) == User.id", viewonly=True, lazy="selectin"
    )
    document: Mapped[Document] = relationship(
        primaryjoin="foreign(DocumentRevision.document_id) == Document.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("document_id", "revision_number"),
        # At most one current effective revision per document.
        Index(
            "uq_document_revisions_one_effective",
            "document_id",
            unique=True,
            postgresql_where=text("status = 'effective'"),
        ),
        # At most one open (unpublished, unwithdrawn) revision per document.
        Index(
            "uq_document_revisions_one_open",
            "document_id",
            unique=True,
            postgresql_where=text("status IN ('draft','in_review','changes_requested','approved')"),
        ),
        CheckConstraint("status <> 'effective' OR published_at IS NOT NULL", name="published_at"),
        CheckConstraint("status <> 'withdrawn' OR withdrawn_reason IS NOT NULL", name="withdrawn_reason"),
        fks={
            "document_id": "documents",
            "editor_id": "users",
            "published_by_id": "users",
            "supersedes_id": "document_revisions",
            "change_request_id": "change_requests",
        },
    )


class ReviewRequest(WorkspaceOwned, Base):
    """Stakeholder review round linked to exactly one target version."""

    __tablename__ = "review_requests"

    code: Mapped[str] = mapped_column(String(24))
    target_type: Mapped[ReviewTargetType] = mapped_column(db_enum(ReviewTargetType, "review_target_type"))
    document_revision_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    change_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    target_content_hash: Mapped[str] = mapped_column(String(64))
    round_number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    requester_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[ReviewStatus] = mapped_column(db_enum(ReviewStatus, "review_status"), default=ReviewStatus.REQUESTED)
    message: Mapped[str] = mapped_column(Text, default="")
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)

    requester: Mapped[User] = relationship(
        primaryjoin="foreign(ReviewRequest.requester_id) == User.id", viewonly=True, lazy="selectin"
    )
    author: Mapped[User] = relationship(
        primaryjoin="foreign(ReviewRequest.author_id) == User.id", viewonly=True, lazy="selectin"
    )
    assignments: Mapped[list[ReviewAssignment]] = relationship(
        primaryjoin="foreign(ReviewAssignment.review_id) == ReviewRequest.id", viewonly=True, lazy="selectin"
    )
    decisions: Mapped[list[ReviewDecision]] = relationship(
        primaryjoin="foreign(ReviewDecision.review_id) == ReviewRequest.id",
        viewonly=True,
        lazy="selectin",
        order_by="ReviewDecision.decided_at",
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint(
            "(target_type = 'document_revision' AND document_revision_id IS NOT NULL "
            "AND change_version_id IS NULL) OR "
            "(target_type = 'change_version' AND change_version_id IS NOT NULL "
            "AND document_revision_id IS NULL)",
            name="exactly_one_target",
        ),
        CheckConstraint("status <> 'canceled' OR cancel_reason IS NOT NULL", name="cancel_reason"),
        Index("ix_review_requests_ws_dept_status", "workspace_id", "department_id", "status"),
        fks={
            "document_revision_id": "document_revisions",
            "change_version_id": "change_versions",
            "requester_id": "users",
            "author_id": "users",
            "department_id": "departments",
        },
    )


class ReviewAssignment(WorkspaceOwned, Base):
    __tablename__ = "review_assignments"

    review_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    kind: Mapped[AssignmentKind] = mapped_column(db_enum(AssignmentKind, "assignment_kind"))

    reviewer: Mapped[User] = relationship(
        primaryjoin="foreign(ReviewAssignment.reviewer_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("review_id", "reviewer_id"),
        fks={"review_id": "review_requests", "reviewer_id": "users"},
    )


class ReviewDecision(WorkspaceOwned, Base):
    """A decision binds to the exact content hash that was reviewed."""

    __tablename__ = "review_decisions"

    review_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    assignment_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    decision: Mapped[ReviewDecisionType] = mapped_column(db_enum(ReviewDecisionType, "review_decision_type"))
    comment: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    reviewer: Mapped[User] = relationship(
        primaryjoin="foreign(ReviewDecision.reviewer_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        CheckConstraint("decision <> 'request_changes' OR length(trim(comment)) > 0", name="changes_reason"),
        fks={
            "review_id": "review_requests",
            "assignment_id": "review_assignments",
            "reviewer_id": "users",
        },
    )


class ReviewComment(WorkspaceOwned, Base):
    """Non-blocking comments (consulted stakeholders or any assignee)."""

    __tablename__ = "review_comments"

    review_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    body: Mapped[str] = mapped_column(Text)

    author: Mapped[User] = relationship(
        primaryjoin="foreign(ReviewComment.author_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(fks={"review_id": "review_requests", "author_id": "users"})
