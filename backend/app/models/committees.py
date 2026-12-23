from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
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
    AttendeeStatus,
    CommitteeStatus,
    MeetingFrequency,
    MeetingStatus,
    MinutesStatus,
    db_enum,
)
from app.models.identity import Department, User


class Committee(WorkspaceOwned, Base):
    __tablename__ = "committees"

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(Text, default="")
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    chair_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    coordinator_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    meeting_frequency: Mapped[MeetingFrequency] = mapped_column(db_enum(MeetingFrequency, "meeting_frequency"))
    status: Mapped[CommitteeStatus] = mapped_column(
        db_enum(CommitteeStatus, "committee_status"), default=CommitteeStatus.ACTIVE
    )
    version: Mapped[int] = mapped_column(Integer, default=1)

    chair: Mapped[User] = relationship(
        primaryjoin="foreign(Committee.chair_id) == User.id", viewonly=True, lazy="selectin"
    )
    coordinator: Mapped[User] = relationship(
        primaryjoin="foreign(Committee.coordinator_id) == User.id", viewonly=True, lazy="selectin"
    )
    department: Mapped[Department] = relationship(
        primaryjoin="foreign(Committee.department_id) == Department.id", viewonly=True, lazy="selectin"
    )
    members: Mapped[list[CommitteeMember]] = relationship(
        primaryjoin="foreign(CommitteeMember.committee_id) == Committee.id", viewonly=True, lazy="selectin"
    )
    program_links: Mapped[list[CommitteeProgram]] = relationship(
        primaryjoin="foreign(CommitteeProgram.committee_id) == Committee.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        fks={"department_id": "departments", "chair_id": "users", "coordinator_id": "users"},
    )


class CommitteeMember(WorkspaceOwned, Base):
    __tablename__ = "committee_members"

    committee_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    member_role: Mapped[str] = mapped_column(String(40), default="member")

    user: Mapped[User] = relationship(
        primaryjoin="foreign(CommitteeMember.user_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("committee_id", "user_id"),
        fks={"committee_id": "committees", "user_id": "users"},
    )


class CommitteeProgram(WorkspaceOwned, Base):
    __tablename__ = "committee_programs"

    committee_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    program_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    __table_args__ = ws_args(
        UniqueConstraint("committee_id", "program_id"),
        fks={"committee_id": "committees", "program_id": "programs"},
    )


class Meeting(WorkspaceOwned, Base):
    __tablename__ = "meetings"

    code: Mapped[str] = mapped_column(String(24))
    committee_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(300))
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scheduled_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    location: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[MeetingStatus] = mapped_column(
        db_enum(MeetingStatus, "meeting_status"), default=MeetingStatus.PLANNED
    )
    held_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalized_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer, default=1)

    committee: Mapped[Committee] = relationship(
        primaryjoin="foreign(Meeting.committee_id) == Committee.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        CheckConstraint("scheduled_end > scheduled_start", name="time_order"),
        CheckConstraint("status <> 'canceled' OR cancel_reason IS NOT NULL", name="cancel_reason"),
        Index("ix_meetings_ws_dept_status", "workspace_id", "department_id", "status"),
        fks={
            "committee_id": "committees",
            "department_id": "departments",
            "reviewed_by_id": "users",
            "finalized_by_id": "users",
            "created_by_id": "users",
        },
    )


class MeetingAttendee(WorkspaceOwned, Base):
    __tablename__ = "meeting_attendees"

    meeting_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    status: Mapped[AttendeeStatus] = mapped_column(
        db_enum(AttendeeStatus, "attendee_status"), default=AttendeeStatus.INVITED
    )

    user: Mapped[User] = relationship(
        primaryjoin="foreign(MeetingAttendee.user_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("meeting_id", "user_id"),
        fks={"meeting_id": "meetings", "user_id": "users"},
    )


class AgendaItem(WorkspaceOwned, Base):
    __tablename__ = "agenda_items"

    meeting_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    description: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(Text, default="")

    owner: Mapped[User | None] = relationship(
        primaryjoin="foreign(AgendaItem.owner_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("meeting_id", "sequence"),
        fks={"meeting_id": "meetings", "owner_id": "users"},
    )


class MinutesRevision(WorkspaceOwned, Base):
    """Minutes versions. Finalized minutes are read-only; amendments create a new revision."""

    __tablename__ = "minutes_revisions"

    meeting_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    revision_number: Mapped[int] = mapped_column(Integer)
    body_markdown: Mapped[str] = mapped_column(Text)
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    status: Mapped[MinutesStatus] = mapped_column(db_enum(MinutesStatus, "minutes_status"), default=MinutesStatus.DRAFT)
    amendment_reason: Mapped[str | None] = mapped_column(Text)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    author: Mapped[User] = relationship(
        primaryjoin="foreign(MinutesRevision.author_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("meeting_id", "revision_number"),
        Index(
            "uq_minutes_one_draft",
            "meeting_id",
            unique=True,
            postgresql_where=text("status = 'draft'"),
        ),
        CheckConstraint("revision_number = 1 OR amendment_reason IS NOT NULL", name="amendment_reason"),
        fks={"meeting_id": "meetings", "author_id": "users"},
    )


class MeetingDecision(WorkspaceOwned, Base):
    __tablename__ = "meeting_decisions"

    code: Mapped[str] = mapped_column(String(24))
    meeting_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    agenda_item_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    decision_text: Mapped[str] = mapped_column(Text)
    program_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    recorded_by_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    recorded_by: Mapped[User] = relationship(
        primaryjoin="foreign(MeetingDecision.recorded_by_id) == User.id", viewonly=True, lazy="selectin"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "code"),
        fks={
            "meeting_id": "meetings",
            "agenda_item_id": "agenda_items",
            "program_id": "programs",
            "department_id": "departments",
            "recorded_by_id": "users",
        },
    )
