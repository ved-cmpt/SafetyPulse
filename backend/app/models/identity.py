from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import clock
from app.db.base import Base, WorkspaceOwned, ws_args
from app.models.enums import Role, db_enum


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), default="America/Edmonton")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    seed_reference_date: Mapped[date | None] = mapped_column(Date)
    added_records: Mapped[int] = mapped_column(Integer, default=0)
    reset_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=clock.utcnow, server_default=func.now()
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=clock.utcnow, server_default=func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class DemoSession(Base):
    """Server-side session. Only a SHA-256 hash of the opaque cookie token is stored."""

    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # current persona must be a user of the same workspace
        ForeignKeyConstraint(["workspace_id", "user_id"], ["users.workspace_id", "users.id"]),
    )


class Department(WorkspaceOwned, Base):
    __tablename__ = "departments"

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")

    __table_args__ = ws_args(UniqueConstraint("workspace_id", "code"))


class User(WorkspaceOwned, Base):
    """Synthetic persona. No passwords or real contact details are stored."""

    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(60))
    display_name: Mapped[str] = mapped_column(String(120))
    job_title: Mapped[str] = mapped_column(String(120))
    role: Mapped[Role] = mapped_column(db_enum(Role, "role"))
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    persona_summary: Mapped[str] = mapped_column(Text, default="")

    department: Mapped[Department] = relationship(
        primaryjoin="foreign(User.department_id) == Department.id", viewonly=True, lazy="joined", innerjoin=True
    )
    memberships: Mapped[list[DepartmentMembership]] = relationship(
        primaryjoin="foreign(DepartmentMembership.user_id) == User.id", viewonly=True, lazy="select"
    )

    __table_args__ = ws_args(
        UniqueConstraint("workspace_id", "username"),
        fks={"department_id": "departments"},
    )


class DepartmentMembership(WorkspaceOwned, Base):
    """Department scope for a user. Records outside a user's departments are hidden (404)."""

    __tablename__ = "department_memberships"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    __table_args__ = ws_args(
        UniqueConstraint("user_id", "department_id"),
        fks={"user_id": "users", "department_id": "departments"},
    )


class CodeCounter(Base):
    """Per-workspace sequence used to generate stable reference codes (PRG-001, ...)."""

    __tablename__ = "code_counters"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    prefix: Mapped[str] = mapped_column(String(20), primary_key=True)
    next_value: Mapped[int] = mapped_column(Integer, default=1)


class RateEvent(Base):
    """Sliding-window rate limit ledger. Buckets contain hashed identifiers only."""

    __tablename__ = "rate_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    bucket: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_rate_events_bucket_created", "bucket", "created_at"),)
