"""Per-request context: who is acting, in which workspace, with which department scope."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, TypeVar

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.errors import NotFound, RateLimited, version_conflict
from app.models import DemoSession, User, Workspace
from app.models.enums import Role

T = TypeVar("T")


@dataclass
class Ctx:
    db: Session
    workspace: Workspace
    user: User
    session: DemoSession | None = None
    request_id: str | None = None
    scope: frozenset[uuid.UUID] = field(default_factory=frozenset)

    @property
    def ws_id(self) -> uuid.UUID:
        return self.workspace.id

    @property
    def role(self) -> Role:
        return self.user.role

    @property
    def tz(self) -> str:
        return self.workspace.timezone

    def now(self) -> datetime:
        return clock.utcnow()

    def today(self) -> date:
        return clock.local_today(self.workspace.timezone)

    def is_role(self, *roles: Role) -> bool:
        return self.user.role in roles

    def in_scope(self, department_id: uuid.UUID | None) -> bool:
        return department_id is not None and department_id in self.scope


def build_ctx(
    db: Session,
    workspace: Workspace,
    user: User,
    session: DemoSession | None = None,
    request_id: str | None = None,
) -> Ctx:
    scope = frozenset(m.department_id for m in user.memberships)
    return Ctx(db=db, workspace=workspace, user=user, session=session, request_id=request_id, scope=scope)


def check_version(obj: Any, expected: int | None) -> None:
    """Optimistic concurrency: the client must send the version it last saw."""
    if expected is None:
        return
    if obj.version != expected:
        raise version_conflict(expected, obj.version)


def bump(obj: Any) -> None:
    obj.version = (obj.version or 0) + 1


def get_or_404[T](ctx: Ctx, model: type[T], record_id: uuid.UUID, *, lock: bool = False) -> T:
    stmt = select(model).where(model.id == record_id, model.workspace_id == ctx.ws_id)  # type: ignore[attr-defined]
    if lock:
        stmt = stmt.with_for_update()
    obj = ctx.db.scalars(stmt).first()
    if obj is None:
        raise NotFound(f"{model.__name__} not found")
    return obj


def consume_record_quota(ctx: Ctx, count: int = 1) -> None:
    """Demo workspaces may add at most DEMO_MAX_RECORDS new records (atomic counter)."""
    if not ctx.workspace.is_demo:
        return
    limit = get_settings().demo_max_records
    result = ctx.db.execute(
        update(Workspace)
        .where(Workspace.id == ctx.ws_id, Workspace.added_records + count <= limit)
        .values(added_records=Workspace.added_records + count)
        .returning(Workspace.added_records)
    ).first()
    if result is None:
        raise RateLimited(
            f"This demo workspace has reached its limit of {limit} added records. Reset the demo to start again.",
            code="quota_exceeded",
        )
    ctx.workspace.added_records = result[0]
