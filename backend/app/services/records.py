"""Shared helpers: reference codes, audit events, notifications and rate limiting."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import RateLimited
from app.models import AuditEvent, Notification, RateEvent
from app.models.enums import Priority
from app.services.context import Ctx


def next_code(db: Session, workspace_id: uuid.UUID, prefix: str, width: int = 3) -> str:
    """Atomically allocate the next reference code for a prefix within a workspace."""
    value = db.execute(
        text(
            """
            INSERT INTO code_counters (workspace_id, prefix, next_value) VALUES (:ws, :prefix, 2)
            ON CONFLICT (workspace_id, prefix)
            DO UPDATE SET next_value = code_counters.next_value + 1
            RETURNING next_value - 1
            """
        ),
        {"ws": workspace_id, "prefix": prefix},
    ).scalar_one()
    return f"{prefix}-{value:0{width}d}"


def _json_safe(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + "…"
    return value


def snapshot(obj: Any, fields: list[str]) -> dict[str, Any]:
    """Allowlisted field snapshot for audit before/after values."""
    return {f: _json_safe(getattr(obj, f, None)) for f in fields}


def audit(
    ctx: Ctx,
    action: str,
    resource_type: str,
    resource: Any,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    note: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        workspace_id=ctx.ws_id,
        actor_id=ctx.user.id,
        action=action,
        resource_type=resource_type,
        resource_id=resource.id,
        resource_code=getattr(resource, "code", None),
        department_id=getattr(resource, "department_id", None),
        before=before,
        after=after,
        note=note,
        request_id=ctx.request_id,
        created_at=clock.utcnow(),
    )
    ctx.db.add(event)
    return event


def notify(
    db: Session,
    workspace_id: uuid.UUID,
    recipients: Iterable[uuid.UUID | None],
    *,
    event_type: str,
    title: str,
    resource_type: str,
    resource_id: uuid.UUID,
    link: str,
    body: str = "",
    priority: Priority = Priority.MEDIUM,
    dedupe_key: str | None = None,
    exclude: uuid.UUID | None = None,
) -> int:
    """Create in-app notifications. With a dedupe_key, repeated calls create nothing new."""
    created = 0
    now = clock.utcnow()
    for rid in {r for r in recipients if r is not None and r != exclude}:
        stmt = (
            pg_insert(Notification)
            .values(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                recipient_id=rid,
                event_type=event_type,
                title=title[:300],
                body=body,
                priority=priority,
                resource_type=resource_type,
                resource_id=resource_id,
                link=link,
                dedupe_key=dedupe_key,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(
                index_elements=["workspace_id", "recipient_id", "dedupe_key"],
                index_where=text("dedupe_key IS NOT NULL"),
            )
            .returning(Notification.id)
        )
        # count via RETURNING: rowcount is not reliable for INSERT .. ON CONFLICT DO NOTHING across drivers
        created += len(db.execute(stmt).all())
    return created


def rate_limit(db: Session, bucket: str, limit: int, window: timedelta, message: str) -> None:
    """Sliding-window limiter backed by the database (works across processes)."""
    now = clock.utcnow()
    count = db.scalar(
        select(func.count())
        .select_from(RateEvent)
        .where(RateEvent.bucket == bucket, RateEvent.created_at > now - window)
    )
    if (count or 0) >= limit:
        raise RateLimited(message)
    db.add(RateEvent(bucket=bucket, created_at=now))


def purge_rate_events(db: Session, older_than: timedelta = timedelta(hours=2)) -> int:
    result = db.execute(delete(RateEvent).where(RateEvent.created_at < clock.utcnow() - older_than))
    return result.rowcount or 0  # type: ignore[attr-defined]
