"""Actions, change management and improvement initiatives."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, WorkspaceOwned, ws_args
from app.models.case import ActionSubmission
from app.models.enums import (
    ActionCategory,
    ActionSource,
    ActionStatus,
    ChangeStatus,
    EffectivenessOutcome,
    ImprovementStatus,
    Priority,
    db_enum,
)
from app.models.identity import Department, User
from app.models.programs import Program

ACTION_SOURCE_COLUMNS = {
    ActionSource.PROGRAM_REVIEW: "program_review_id",
    ActionSource.OBLIGATION_OCCURRENCE: "obligation_occurrence_id",
    ActionSource.MEETING_DECISION: "meeting_decision_id",
    ActionSource.REVIEW_REQUEST: "review_request_id",
    ActionSource.CHANGE_REQUEST: "change_request_id",
    ActionSource.IMPROVEMENT: "improvement_id",
}


def _exactly_one_source_sql() -> str:
    parts = []
    for source, col in ACTION_SOURCE_COLUMNS.items():
        others = [c for c in ACTION_SOURCE_COLUMNS.values() if c != col]
        cond = f"(source_type = '{source.value}' AND {col} IS NOT NULL AND " + " AND ".join(
            f"{o} IS NULL" for o in others
        )
        parts.append(cond + ")")
    return " OR ".join(parts)


class Action(WorkspaceOwned, Base):
    __tablename__ = "actions"

    code: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[ActionSource] = mapped_column(db_enum(ActionSource, "action_source"))
    program_review_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    obligation_occurrence_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    meeting_decision_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    review_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    change_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    improvement_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    program_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    assignee_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    verifier_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    priority: Mapped[Priority] = mapped_column(db_enum(Priority, "priority"), default=Priority.MEDIUM)
    due_date: Mapped[date] = mapped_column(Date)
    completion_criteria: Mapped[str] = mapped_column(Text)
    category: Mapped[ActionCategory | None] = mapped_column(db_enum(ActionCategory, "action_category"))
    status: Mapped[ActionStatus] = mapped_column(db_enum(ActionStatus, "action_status"), default=ActionStatus.OPEN)
    is_required: Mapped[bool] = mapped_column(Boolean, default=True)
    external_reference: Mapped[str | None] = mapped_column(String(120))
    completion_summary: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    canceled_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    reopened_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    version: Mapped[int] = mapped_column(Integer, default=1)

    submissions: Mapped[list[ActionSubmission]] = relationship(
        primaryjoin="Action.id == foreign(ActionSubmission.action_id)",
        order_by="ActionSubmission.attempt",
        viewonly=True,
        lazy="selectin",
    )
    assignee: Mapped[User] = relationship(
        primaryjoin="foreign(Action.assignee_id) == User.id", viewonly=True, lazy="selectin"
    )
    verifier: Mapped[User | None] = relationship(
        primaryjoin="foreign(Action.verifier_id) == User.id", viewonly=True, lazy="selectin"
    )
    verified_by: Mapped[User | None] = relationship(
        primaryjoin="foreign(Action.verified_by_id) == User.id", viewonly=True, lazy="selectin"
    )
    department: Mapped[Department] = relationship(
        primaryjoin="foreign(Action.department_id) == Department.id", viewonly=True, lazy="selectin"
    )
    program: Mapped[Program | None] = relationship(
        primaryjoin="foreign(Action.program_id) == Program.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint(_exactly_one_source_sql(), name="exactly_one_source"),
        CheckConstraint(
            "verified_by_id IS NULL OR (verified_by_id <> assignee_id AND "
            "(submitted_by_id IS NULL OR verified_by_id <> submitted_by_id))",
            name="independent_verification",
        ),
        CheckConstraint("status <> 'canceled' OR cancel_reason IS NOT NULL", name="cancel_reason"),
        CheckConstraint("status <> 'verified' OR verified_at IS NOT NULL", name="verified_at"),
        Index("ix_actions_ws_dept_status_due", "workspace_id", "department_id", "status", "due_date"),
        Index("ix_actions_program", "program_id"),
        Index("ix_actions_assignee", "assignee_id"),
        Index("ix_actions_change", "change_request_id"),
        Index("ix_actions_meeting_decision", "meeting_decision_id"),
        Index("ix_actions_improvement", "improvement_id"),
        fks={
            "program_review_id": "program_reviews",
            "obligation_occurrence_id": "obligation_occurrences",
            "meeting_decision_id": "meeting_decisions",
            "review_request_id": "review_requests",
            "change_request_id": "change_requests",
            "improvement_id": "improvements",
            "program_id": "programs",
            "department_id": "departments",
            "assignee_id": "users",
            "verifier_id": "users",
            "created_by_id": "users",
            "submitted_by_id": "users",
            "verified_by_id": "users",
            "canceled_by_id": "users",
        },
    )


class ActionEvent(WorkspaceOwned, Base):
    __tablename__ = "action_events"

    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    action_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    from_status: Mapped[str | None] = mapped_column(String(40))
    to_status: Mapped[str | None] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict | None] = mapped_column(JSON)

    actor: Mapped[User] = relationship(
        primaryjoin="foreign(ActionEvent.actor_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(fks={"action_id": "actions", "actor_id": "users"})


class ChangeRequest(WorkspaceOwned, Base):
    __tablename__ = "change_requests"

    code: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300))
    proposer_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    target_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[ChangeStatus] = mapped_column(db_enum(ChangeStatus, "change_status"), default=ChangeStatus.DRAFT)
    decision_reason: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    implementation_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    effectiveness_due_date: Mapped[date | None] = mapped_column(Date)
    effectiveness_result: Mapped[str | None] = mapped_column(Text)
    effectiveness_outcome: Mapped[EffectivenessOutcome | None] = mapped_column(
        db_enum(EffectivenessOutcome, "effectiveness_outcome")
    )
    effectiveness_reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    effectiveness_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closure_exception_rationale: Mapped[str | None] = mapped_column(Text)
    closed_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    external_reference: Mapped[str | None] = mapped_column(String(120))
    # Context only: an action keeps its single origin.
    related_action_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    affected_teams: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    # When set, no outcome can be recorded until the follow-up period is over.
    follow_up_start: Mapped[date | None] = mapped_column(Date)
    follow_up_end: Mapped[date | None] = mapped_column(Date)
    version: Mapped[int] = mapped_column(Integer, default=1)

    proposer: Mapped[User] = relationship(
        primaryjoin="foreign(ChangeRequest.proposer_id) == User.id", viewonly=True, lazy="selectin"
    )
    owner: Mapped[User] = relationship(
        primaryjoin="foreign(ChangeRequest.owner_id) == User.id", viewonly=True, lazy="selectin"
    )
    department: Mapped[Department] = relationship(
        primaryjoin="foreign(ChangeRequest.department_id) == Department.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint(
            "closed_by_id IS NULL OR (closed_by_id <> proposer_id AND closed_by_id <> owner_id)",
            name="independent_closure",
        ),
        CheckConstraint(
            "status <> 'closed' OR (effectiveness_result IS NOT NULL AND closed_at IS NOT NULL)",
            name="closure_requires_effectiveness",
        ),
        Index("ix_changes_ws_dept_status", "workspace_id", "department_id", "status"),
        fks={
            "proposer_id": "users",
            "owner_id": "users",
            "department_id": "departments",
            "effectiveness_reviewed_by_id": "users",
            "closed_by_id": "users",
        },
        alter_fks={"approved_version_id": "change_versions", "related_action_id": "actions"},
    )


class ChangeVersion(WorkspaceOwned, Base):
    """Proposal content. Frozen (content_hash fixed) once it is sent for stakeholder review."""

    __tablename__ = "change_versions"

    change_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text, default="")
    current_state: Mapped[str] = mapped_column(Text, default="")
    proposed_state: Mapped[str] = mapped_column(Text, default="")
    impact_people: Mapped[str] = mapped_column(Text, default="")
    impact_processes: Mapped[str] = mapped_column(Text, default="")
    impact_documentation: Mapped[str] = mapped_column(Text, default="")
    impact_training: Mapped[str] = mapped_column(Text, default="")
    impact_safety_environment: Mapped[str] = mapped_column(Text, default="")
    risk_summary: Mapped[str] = mapped_column(Text, default="")
    implementation_plan: Mapped[str] = mapped_column(Text, default="")
    communication_training_needs: Mapped[str] = mapped_column(Text, default="")
    rollback_plan: Mapped[str] = mapped_column(Text, default="")
    effectiveness_review_plan: Mapped[str] = mapped_column(Text, default="")
    success_criteria: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64))
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision_note: Mapped[str | None] = mapped_column(Text)

    affected_documents: Mapped[list[ChangeAffectedDocument]] = relationship(
        primaryjoin="foreign(ChangeAffectedDocument.change_version_id) == ChangeVersion.id",
        viewonly=True,
        lazy="selectin",
    )
    affected_programs: Mapped[list[ChangeAffectedProgram]] = relationship(
        primaryjoin="foreign(ChangeAffectedProgram.change_version_id) == ChangeVersion.id",
        viewonly=True,
        lazy="selectin",
    )
    affected_departments: Mapped[list[ChangeAffectedDepartment]] = relationship(
        primaryjoin="foreign(ChangeAffectedDepartment.change_version_id) == ChangeVersion.id",
        viewonly=True,
        lazy="selectin",
    )

    __table_args__ = ws_args(
        UniqueConstraint("change_id", "version_number"),
        fks={"change_id": "change_requests", "created_by_id": "users"},
    )


class ChangeAffectedDocument(WorkspaceOwned, Base):
    __tablename__ = "change_affected_documents"

    change_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    requires_revision: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = ws_args(
        UniqueConstraint("change_version_id", "document_id"),
        fks={"change_version_id": "change_versions", "document_id": "documents"},
    )


class ChangeAffectedProgram(WorkspaceOwned, Base):
    __tablename__ = "change_affected_programs"

    change_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    program_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    __table_args__ = ws_args(
        UniqueConstraint("change_version_id", "program_id"),
        fks={"change_version_id": "change_versions", "program_id": "programs"},
    )


class ChangeAffectedDepartment(WorkspaceOwned, Base):
    __tablename__ = "change_affected_departments"

    change_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    __table_args__ = ws_args(
        UniqueConstraint("change_version_id", "department_id"),
        fks={"change_version_id": "change_versions", "department_id": "departments"},
    )


class Improvement(WorkspaceOwned, Base):
    __tablename__ = "improvements"

    code: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300))
    problem_statement: Mapped[str] = mapped_column(Text)
    program_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    metric_name: Mapped[str] = mapped_column(String(200))
    metric_definition: Mapped[str] = mapped_column(Text)
    baseline_value: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    unit: Mapped[str] = mapped_column(String(40))
    baseline_period_start: Mapped[date] = mapped_column(Date)
    baseline_period_end: Mapped[date] = mapped_column(Date)
    target_value: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    target_unit: Mapped[str] = mapped_column(String(40))
    intervention: Mapped[str] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date)
    target_review_date: Mapped[date] = mapped_column(Date)
    status: Mapped[ImprovementStatus] = mapped_column(
        db_enum(ImprovementStatus, "improvement_status"), default=ImprovementStatus.PROPOSED
    )
    lessons_learned: Mapped[str] = mapped_column(Text, default="")
    revise_reason: Mapped[str | None] = mapped_column(Text)
    external_reference: Mapped[str | None] = mapped_column(String(120))
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    # Set when results are calculated by the metrics service instead of typed in.
    metric_key: Mapped[str | None] = mapped_column(String(60))
    baseline_numerator: Mapped[int | None] = mapped_column(Integer)
    baseline_denominator: Mapped[int | None] = mapped_column(Integer)
    baseline_source: Mapped[str] = mapped_column(Text, default="", server_default="")
    version: Mapped[int] = mapped_column(Integer, default=1)

    owner: Mapped[User] = relationship(
        primaryjoin="foreign(Improvement.owner_id) == User.id", viewonly=True, lazy="selectin"
    )
    department: Mapped[Department] = relationship(
        primaryjoin="foreign(Improvement.department_id) == Department.id", viewonly=True, lazy="selectin"
    )
    program: Mapped[Program | None] = relationship(
        primaryjoin="foreign(Improvement.program_id) == Program.id", viewonly=True, lazy="selectin"
    )
    measurements: Mapped[list[ImprovementMeasurement]] = relationship(
        primaryjoin="foreign(ImprovementMeasurement.improvement_id) == Improvement.id",
        viewonly=True,
        lazy="selectin",
        order_by="ImprovementMeasurement.period_start",
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint("unit = target_unit", name="target_unit_matches"),
        CheckConstraint("baseline_period_end >= baseline_period_start", name="baseline_period"),
        CheckConstraint("approved_by_id IS NULL OR approved_by_id <> owner_id", name="independent_approval"),
        CheckConstraint("completed_by_id IS NULL OR completed_by_id <> owner_id", name="independent_completion"),
        Index("ix_improvements_ws_dept_status", "workspace_id", "department_id", "status"),
        fks={
            "program_id": "programs",
            "department_id": "departments",
            "owner_id": "users",
            "approved_by_id": "users",
            "completed_by_id": "users",
            "created_by_id": "users",
        },
    )


class ImprovementMeasurement(WorkspaceOwned, Base):
    __tablename__ = "improvement_measurements"

    improvement_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    value: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    unit: Mapped[str] = mapped_column(String(40))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    numerator: Mapped[int | None] = mapped_column(Integer)
    denominator: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(Text, default="", server_default="")
    evidence: Mapped[str] = mapped_column(Text, default="")
    assessment: Mapped[str] = mapped_column(Text, default="")
    recorded_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    recorded_by: Mapped[User] = relationship(
        primaryjoin="foreign(ImprovementMeasurement.recorded_by_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        CheckConstraint("period_end >= period_start", name="period_order"),
        fks={"improvement_id": "improvements", "recorded_by_id": "users"},
    )
