from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Forbidden, ValidationFailed
from app.core.logging import request_id_var
from app.core.security import CSRF_HEADER, SESSION_COOKIE, csrf_valid
from app.db.session import get_db
from app.models import User, Workspace
from app.services import demo
from app.services.context import Ctx, build_ctx
from app.services.records import rate_limit

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

DB = Annotated[Session, Depends(get_db)]


def get_ctx(request: Request, db: DB) -> Iterator[Ctx]:
    """Authenticate the session cookie, enforce CSRF for writes and build the request context.

    The transaction is committed after the endpoint returns successfully and rolled back on error,
    so state changes and their audit events are always committed together.
    """
    token = request.cookies.get(SESSION_COOKIE)
    session = demo.resolve_session(db, token)
    if request.method in UNSAFE:
        assert token is not None
        if not csrf_valid(token, request.headers.get(CSRF_HEADER)):
            raise Forbidden("Missing or invalid CSRF token. Reload the page and try again.", code="csrf_failed")
        settings = get_settings()
        rate_limit(
            db,
            f"writes:{session.workspace_id}",
            settings.demo_max_writes_per_hour,
            timedelta(hours=1),
            "Too many changes in a short period. Please slow down.",
        )
    workspace = db.get(Workspace, session.workspace_id)
    user = db.get(User, session.user_id)
    if workspace is None or user is None or not user.is_active:
        raise Forbidden("Your demo persona is no longer available.", code="persona_unavailable")
    demo.touch(db, session, workspace)
    ctx = build_ctx(db, workspace, user, session, request_id_var.get())
    try:
        yield ctx
        db.commit()
    except Exception:
        db.rollback()
        raise


# scope="function": commit/rollback runs before the response is sent to the client
CtxDep = Annotated[Ctx, Depends(get_ctx, scope="function")]


class PageParams:
    def __init__(
        self,
        page: Annotated[int, Query(ge=1, le=10000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    ):
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


PageDep = Annotated[PageParams, Depends()]


def parse_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    if value.lower() in ("1", "true", "yes"):
        return True
    if value.lower() in ("0", "false", "no"):
        return False
    raise ValidationFailed("Invalid boolean", field_errors={"value": "Use true or false"})
