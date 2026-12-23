"""Per-visitor isolated demo workspaces, sessions, persona switching and reset."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.errors import NotFound, RateLimited, Unauthorized
from app.core.security import hash_client_key, hash_token, new_session_token
from app.models import DemoSession, User, Workspace
from app.models.enums import Role
from app.seed.builder import create_seeded_workspace
from app.services.context import Ctx
from app.services.records import audit, rate_limit

DEFAULT_PERSONA = "morgan.hale"
# Seeding is mostly Python work. Several at once in one process slow each other down far more than
# taking turns does, so visitors who arrive together are served one after another.
_seeding = threading.Lock()


def _expiry(created: datetime, last_seen: datetime) -> datetime:
    s = get_settings()
    return min(
        created + timedelta(hours=s.demo_session_absolute_hours), last_seen + timedelta(minutes=s.demo_session_ttl)
    )


def create_demo_session(db: Session, client_ip: str) -> tuple[str, DemoSession]:
    settings = get_settings()
    rate_limit(
        db,
        f"demo_session:{hash_client_key(client_ip)}",
        settings.demo_sessions_per_ip_per_hour,
        timedelta(hours=1),
        "Too many demo sessions were started from your network. Try again later.",
    )
    now = clock.utcnow()
    active = db.scalar(
        select(func.count()).select_from(Workspace).where(Workspace.is_demo.is_(True), Workspace.expires_at > now)
    )
    if (active or 0) >= settings.demo_max_active_workspaces:
        raise RateLimited("The demo is busy right now. Please try again in a few minutes.")
    with _seeding:
        ws, _counts = create_seeded_workspace(db, timezone=settings.workspace_timezone, expires_at=_expiry(now, now))
    persona = db.scalar(select(User).where(User.workspace_id == ws.id, User.username == DEFAULT_PERSONA))
    assert persona is not None
    token = new_session_token()
    session = DemoSession(
        token_hash=hash_token(token),
        workspace_id=ws.id,
        user_id=persona.id,
        created_at=now,
        last_seen_at=now,
        absolute_expires_at=now + timedelta(hours=settings.demo_session_absolute_hours),
    )
    db.add(session)
    db.commit()
    return token, session


def resolve_session(db: Session, token: str | None) -> DemoSession:
    if not token:
        raise Unauthorized("No active demo session. Start the demo to continue.", code="no_session")
    session = db.scalar(select(DemoSession).where(DemoSession.token_hash == hash_token(token)))
    now = clock.utcnow()
    if session is None or session.revoked_at is not None:
        raise Unauthorized("Your demo session is no longer valid. Start a new demo.", code="session_invalid")
    ttl = timedelta(minutes=get_settings().demo_session_ttl)
    if now >= session.absolute_expires_at or now - session.last_seen_at >= ttl:
        raise Unauthorized("Your demo session has expired. Start a new demo.", code="session_expired")
    return session


def touch(db: Session, session: DemoSession, workspace: Workspace) -> None:
    """Sliding inactivity window, written at most once a minute."""
    now = clock.utcnow()
    if now - session.last_seen_at < timedelta(seconds=60):
        return
    session.last_seen_at = now
    workspace.last_activity_at = now
    if workspace.is_demo:
        workspace.expires_at = _expiry(session.created_at, now)


def switch_persona(ctx: Ctx, user_id: uuid.UUID) -> User:
    user = ctx.db.scalar(
        select(User).where(User.id == user_id, User.workspace_id == ctx.ws_id, User.is_active.is_(True))
    )
    if user is None:
        raise NotFound("That persona is not part of this demo workspace.")
    assert ctx.session is not None
    ctx.session.user_id = user.id
    audit(ctx, "persona_switch", "user", user, after={"persona": user.username, "role": user.role.value})
    return user


def reset_workspace(ctx: Ctx) -> DemoSession:
    """Replace the visitor's workspace with a freshly seeded one. Other workspaces are untouched."""
    assert ctx.session is not None
    db = ctx.db
    old_ws_id = ctx.ws_id
    reset_count = ctx.workspace.reset_count + 1
    now = clock.utcnow()
    ws, _ = create_seeded_workspace(
        db, timezone=ctx.workspace.timezone, expires_at=_expiry(ctx.session.created_at, now)
    )
    ws.reset_count = reset_count
    current_username = ctx.user.username
    persona = db.scalar(select(User).where(User.workspace_id == ws.id, User.username == current_username)) or db.scalar(
        select(User).where(User.workspace_id == ws.id, User.username == DEFAULT_PERSONA)
    )
    assert persona is not None
    db.execute(
        update(DemoSession).where(DemoSession.id == ctx.session.id).values(workspace_id=ws.id, user_id=persona.id)
    )
    db.execute(text("SET LOCAL safetypulse.allow_purge = 'on'"))
    db.execute(delete(Workspace).where(Workspace.id == old_ws_id))
    db.flush()
    from app.models import AuditEvent

    db.add(
        AuditEvent(
            workspace_id=ws.id,
            actor_id=persona.id,
            action="reset",
            resource_type="workspace",
            resource_id=ws.id,
            after={"reset_count": reset_count},
            request_id=ctx.request_id,
            created_at=now,
        )
    )
    db.flush()
    session = db.get(DemoSession, ctx.session.id)
    assert session is not None
    db.refresh(session)
    return session


def logout(db: Session, session: DemoSession) -> None:
    session.revoked_at = clock.utcnow()


def personas(db: Session, workspace_id: uuid.UUID) -> list[User]:
    order = {
        r: i
        for i, r in enumerate(
            [
                Role.HSE_MANAGER,
                Role.HSE_COORDINATOR,
                Role.PROGRAM_OWNER,
                Role.STAKEHOLDER_REVIEWER,
                Role.VIEWER,
                Role.DEMO_ADMIN,
            ]
        )
    }
    users = list(db.scalars(select(User).where(User.workspace_id == workspace_id, User.is_active.is_(True))))
    return sorted(users, key=lambda u: (order[u.role], u.display_name))
