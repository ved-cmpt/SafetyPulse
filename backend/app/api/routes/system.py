from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, timedelta
from ipaddress import ip_address
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text, update

from app.api.deps import DB, CtxDep, PageDep
from app.core import clock
from app.core.config import get_settings
from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.core.security import CSRF_COOKIE, SESSION_COOKIE, csrf_for
from app.exports.workbook import FORMULA_TRIGGERS, build_workbook, filename_for, safe_text
from app.models import (
    Action,
    AuditEvent,
    ChangeRequest,
    Committee,
    Department,
    DepartmentMembership,
    Document,
    DocumentRevision,
    ExternalReference,
    Improvement,
    ImprovementCase,
    Meeting,
    MeetingDecision,
    Notification,
    Obligation,
    ObligationOccurrence,
    Program,
    ReviewRequest,
    ScheduledRun,
    User,
)
from app.models.enums import ACTION_TERMINAL, OccurrenceStatus, Role
from app.schemas.common import AuditEventOut, DeptRef, Page, UserRef
from app.services import access, cases, demo, metrics
from app.services.context import Ctx, consume_record_quota
from app.services.records import audit, rate_limit

router = APIRouter()


# ---- schemas local to these endpoints ---------------------------------------------------------------
class PersonaOut(UserRef):
    username: str
    is_active: bool = True
    department: DeptRef
    persona_summary: str
    department_ids: list[uuid.UUID] = []


class MeOut(BaseModel):
    user: PersonaOut
    workspace: dict[str, Any]
    capabilities: list[str]
    scope: list[DeptRef]
    unread_notifications: int
    session_expires_at: datetime
    csrf_token: str
    demo_limits: dict[str, int]


class PersonaSwitchIn(BaseModel):
    user_id: uuid.UUID


class ResetIn(BaseModel):
    confirm: bool = Field(description="Must be true: resetting replaces all demo data in this workspace")


class NotificationOut(BaseModel):
    id: uuid.UUID
    event_type: str
    title: str
    body: str
    priority: str
    resource_type: str
    resource_id: uuid.UUID
    link: str
    read_at: datetime | None
    created_at: datetime


class UserCreateIn(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    job_title: str = Field(min_length=2, max_length=120)
    role: Role
    department_id: uuid.UUID
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class UserUpdateIn(BaseModel):
    job_title: str | None = Field(default=None, min_length=2, max_length=120)
    role: Role | None = None
    is_active: bool | None = None
    department_ids: list[uuid.UUID] | None = Field(default=None, max_length=10)


class DepartmentCreateIn(BaseModel):
    code: str = Field(min_length=2, max_length=10, pattern="^[A-Z0-9]+$")
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)


def _persona(u: User) -> PersonaOut:
    p = PersonaOut.model_validate(u, from_attributes=True)
    p.department_ids = [m.department_id for m in u.memberships]
    return p


def _set_cookies(response: Response, token: str, expires: datetime) -> None:
    s = get_settings()
    max_age = int((expires - clock.utcnow()).total_seconds())
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, httponly=True, secure=s.cookies_secure, samesite="lax", path="/"
    )
    response.set_cookie(
        CSRF_COOKIE, csrf_for(token), max_age=max_age, httponly=False, secure=s.cookies_secure, samesite="lax", path="/"
    )


# ---- health ------------------------------------------------------------------------------------------
@router.get("/health/live", tags=["health"])
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", tags=["health"])
def ready(db: DB, response: Response) -> dict[str, Any]:
    try:
        db.execute(text("SELECT 1"))
        version = db.scalar(text("SELECT version_num FROM alembic_version"))
        last_run = db.scalar(select(ScheduledRun.started_at).order_by(ScheduledRun.started_at.desc()).limit(1))
        return {"status": "ok", "schema_version": version, "last_scheduler_run": last_run}
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}


def _client_ip(request: Request) -> str:
    """Visitor address for rate limiting only (stored hashed). Never used for authorization."""
    header = get_settings().client_ip_header
    if header:
        try:
            return str(ip_address(request.headers.get(header, "").strip()))
        except ValueError:
            pass
    return request.client.host if request.client else "unknown"


# ---- demo identity ------------------------------------------------------------------------------------
@router.post("/demo/sessions", status_code=status.HTTP_201_CREATED, tags=["identity"])
def start_demo(request: Request, response: Response, db: DB) -> dict[str, Any]:
    """Provision a private, freshly seeded demo workspace for this visitor and set the session cookie."""
    s = get_settings()
    origin = request.headers.get("origin")
    if s.is_production and origin and origin.rstrip("/") != s.public_base_url.rstrip("/"):
        raise Forbidden("Cross-site demo session requests are not allowed.", code="origin_rejected")
    token, session = demo.create_demo_session(db, _client_ip(request))
    _set_cookies(
        response, token, min(session.absolute_expires_at, session.last_seen_at + timedelta(minutes=s.demo_session_ttl))
    )
    return {"workspace_id": str(session.workspace_id), "csrf_token": csrf_for(token)}


def _me(ctx: Ctx, request: Request) -> MeOut:
    s = get_settings()
    unread = (
        ctx.db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.recipient_id == ctx.user.id, Notification.read_at.is_(None))
        )
        or 0
    )
    depts = ctx.db.scalars(select(Department).where(Department.id.in_(list(ctx.scope))).order_by(Department.name)).all()
    assert ctx.session is not None
    token = request.cookies.get(SESSION_COOKIE, "")
    return MeOut(
        user=_persona(ctx.user),
        workspace={
            "id": str(ctx.ws_id),
            "name": ctx.workspace.name,
            "timezone": ctx.tz,
            "today": ctx.today().isoformat(),
            "is_demo": ctx.workspace.is_demo,
            "added_records": ctx.workspace.added_records,
            "reset_count": ctx.workspace.reset_count,
            "expires_at": ctx.workspace.expires_at.isoformat() if ctx.workspace.expires_at else None,
        },
        capabilities=access.capabilities_for(ctx.role),
        scope=[DeptRef.model_validate(d) for d in depts],
        unread_notifications=int(unread),
        session_expires_at=min(
            ctx.session.absolute_expires_at, ctx.session.last_seen_at + timedelta(minutes=s.demo_session_ttl)
        ),
        csrf_token=csrf_for(token),
        demo_limits={
            "max_records": s.demo_max_records,
            "max_exports_per_hour": s.demo_max_exports_per_hour,
            "inactivity_minutes": s.demo_session_ttl,
            "absolute_hours": s.demo_session_absolute_hours,
        },
    )


@router.get("/me", response_model=MeOut, tags=["identity"])
def me(ctx: CtxDep, request: Request):
    return _me(ctx, request)


@router.get("/demo/personas", response_model=list[PersonaOut], tags=["identity"])
def list_personas(ctx: CtxDep):
    return [_persona(u) for u in demo.personas(ctx.db, ctx.ws_id)]


@router.post("/demo/persona", response_model=MeOut, tags=["identity"])
def switch_persona(ctx: CtxDep, data: PersonaSwitchIn, request: Request):
    """Demo-only: switch the acting synthetic persona within this visitor's own workspace."""
    user = demo.switch_persona(ctx, data.user_id)
    from app.services.context import build_ctx

    return _me(build_ctx(ctx.db, ctx.workspace, user, ctx.session, ctx.request_id), request)


@router.post("/demo/reset", tags=["identity"])
def reset_demo(ctx: CtxDep, data: ResetIn) -> dict[str, Any]:
    """Confirmed reset: replaces only the current visitor's workspace with fresh seed data."""
    if not data.confirm:
        raise ValidationFailed("Confirm the reset to continue.", field_errors={"confirm": "Must be true"})
    session = demo.reset_workspace(ctx)
    return {"workspace_id": str(session.workspace_id), "status": "reset"}


@router.post("/logout", tags=["identity"])
def logout(ctx: CtxDep, response: Response) -> dict[str, str]:
    assert ctx.session is not None
    demo.logout(ctx.db, ctx.session)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"status": "signed_out"}


@router.post("/demo/run-jobs", tags=["identity"])
def run_jobs_now(ctx: CtxDep) -> dict[str, Any]:
    """Demo administrator: run recurrence + reminder jobs for this workspace only (same code as the scheduler)."""
    access.require(ctx, "admin.manage")
    from app.services import obligations as obligation_service
    from app.services.jobs import run_reminders

    created_occ = obligation_service.run_recurrence(ctx.db, ctx.workspace)
    created_notes = run_reminders(ctx.db, ctx.workspace)
    audit(
        ctx, "jobs_run", "workspace", ctx.workspace, after={"occurrences": created_occ, "notifications": created_notes}
    )
    return {"occurrences_created": created_occ, "notifications_created": created_notes}


@router.get("/departments", response_model=list[DeptRef], tags=["identity"])
def departments(ctx: CtxDep):
    return [
        DeptRef.model_validate(d)
        for d in ctx.db.scalars(
            select(Department)
            .where(Department.workspace_id == ctx.ws_id, Department.id.in_(list(ctx.scope)))
            .order_by(Department.name)
        )
    ]


@router.get("/users", response_model=list[PersonaOut], tags=["identity"])
def users(ctx: CtxDep, role: Role | None = None, department_id: uuid.UUID | None = None):
    """Synthetic users who share at least one department with the current persona (for assignment pickers)."""
    stmt = select(User).where(
        User.workspace_id == ctx.ws_id,
        User.is_active.is_(True),
        select(DepartmentMembership.id)
        .where(DepartmentMembership.user_id == User.id, DepartmentMembership.department_id.in_(list(ctx.scope)))
        .exists(),
    )
    if role:
        stmt = stmt.where(User.role == role)
    if department_id:
        stmt = stmt.where(
            select(DepartmentMembership.id)
            .where(DepartmentMembership.user_id == User.id, DepartmentMembership.department_id == department_id)
            .exists()
        )
    return [_persona(u) for u in ctx.db.scalars(stmt.order_by(User.display_name))]


# ---- demo administration ------------------------------------------------------------------------------
def _set_memberships(ctx: Ctx, user: User, dept_ids: list[uuid.UUID]) -> None:
    for d in dept_ids:
        if ctx.db.scalar(select(Department.id).where(Department.id == d, Department.workspace_id == ctx.ws_id)) is None:
            raise ValidationFailed("Unknown department", field_errors={"department_ids": "Unknown department"})
    ctx.db.query(DepartmentMembership).filter(DepartmentMembership.user_id == user.id).delete()
    for d in dict.fromkeys([user.department_id, *dept_ids]):
        ctx.db.add(DepartmentMembership(workspace_id=ctx.ws_id, user_id=user.id, department_id=d))


@router.post("/admin/users", response_model=PersonaOut, status_code=status.HTTP_201_CREATED, tags=["admin"])
def create_user(ctx: CtxDep, data: UserCreateIn):
    access.require(ctx, "admin.manage")
    if (
        ctx.db.scalar(
            select(Department.id).where(Department.id == data.department_id, Department.workspace_id == ctx.ws_id)
        )
        is None
    ):
        raise ValidationFailed("Unknown department", field_errors={"department_id": "Unknown department"})
    consume_record_quota(ctx)
    base = "".join(ch for ch in data.display_name.lower().replace(" ", ".") if ch.isalnum() or ch == ".")[:40] or "user"
    username = base
    n = 1
    while ctx.db.scalar(select(User.id).where(User.workspace_id == ctx.ws_id, User.username == username)):
        n += 1
        username = f"{base}{n}"
    user = User(
        workspace_id=ctx.ws_id,
        username=username,
        display_name=data.display_name,
        job_title=data.job_title,
        role=data.role,
        department_id=data.department_id,
        persona_summary="Added by the demo administrator.",
    )
    ctx.db.add(user)
    ctx.db.flush()
    _set_memberships(ctx, user, data.department_ids)
    ctx.db.flush()
    ctx.db.refresh(user)
    audit(ctx, "create", "user", user, after={"role": data.role.value, "username": username})
    return _persona(user)


@router.patch("/admin/users/{user_id}", response_model=PersonaOut, tags=["admin"])
def update_user(ctx: CtxDep, user_id: uuid.UUID, data: UserUpdateIn):
    access.require(ctx, "admin.manage")
    user = ctx.db.scalar(select(User).where(User.id == user_id, User.workspace_id == ctx.ws_id))
    if user is None:
        raise NotFound("User not found")
    if user.id == ctx.user.id and (data.is_active is False or (data.role and data.role != Role.DEMO_ADMIN)):
        raise ValidationFailed(
            "You cannot deactivate or demote the persona you are using.", field_errors={"role": "Switch persona first"}
        )
    before = {"role": user.role.value, "is_active": user.is_active, "job_title": user.job_title}
    if data.job_title is not None:
        user.job_title = data.job_title
    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
    if data.department_ids is not None:
        _set_memberships(ctx, user, data.department_ids)
    ctx.db.flush()
    ctx.db.refresh(user)
    audit(
        ctx,
        "assignment_change",
        "user",
        user,
        before=before,
        after={"role": user.role.value, "is_active": user.is_active, "job_title": user.job_title},
    )
    return _persona(user)


@router.post("/admin/departments", response_model=DeptRef, status_code=status.HTTP_201_CREATED, tags=["admin"])
def create_department(ctx: CtxDep, data: DepartmentCreateIn):
    access.require(ctx, "admin.manage")
    if ctx.db.scalar(select(Department.id).where(Department.workspace_id == ctx.ws_id, Department.code == data.code)):
        raise ValidationFailed("Department code already exists", field_errors={"code": "Already exists"})
    consume_record_quota(ctx)
    dept = Department(workspace_id=ctx.ws_id, code=data.code, name=data.name, description=data.description)
    ctx.db.add(dept)
    ctx.db.flush()
    # the administrator and HSE managers can see the new department immediately
    for u in ctx.db.scalars(
        select(User).where(User.workspace_id == ctx.ws_id, User.role.in_([Role.DEMO_ADMIN, Role.HSE_MANAGER]))
    ):
        ctx.db.add(DepartmentMembership(workspace_id=ctx.ws_id, user_id=u.id, department_id=dept.id))
    audit(ctx, "create", "department", dept, after={"code": dept.code, "name": dept.name})
    return DeptRef.model_validate(dept)


@router.get("/admin/users", response_model=list[PersonaOut], tags=["admin"])
def admin_users(ctx: CtxDep):
    access.require(ctx, "admin.manage")
    return [
        _persona(u)
        for u in ctx.db.scalars(select(User).where(User.workspace_id == ctx.ws_id).order_by(User.display_name))
    ]


@router.get("/admin/scheduler-runs", tags=["admin"])
def scheduler_runs(ctx: CtxDep, limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, Any]]:
    access.require(ctx, "admin.manage")
    rows = ctx.db.scalars(
        select(ScheduledRun)
        .where(or_(ScheduledRun.workspace_id == ctx.ws_id, ScheduledRun.workspace_id.is_(None)))
        .order_by(ScheduledRun.started_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "job": r.job_name,
            "status": r.status.value,
            "started_at": r.started_at,
            "finished_at": r.finished_at,
            "details": r.details if r.workspace_id else None,
            "error": r.error if r.workspace_id else None,
        }
        for r in rows
    ]


# ---- notifications --------------------------------------------------------------------------------------
@router.get("/notifications", response_model=Page[NotificationOut], tags=["notifications"])
def list_notifications(ctx: CtxDep, pg: PageDep, unread: bool | None = None, event_type: str | None = None):
    stmt = select(Notification).where(Notification.workspace_id == ctx.ws_id, Notification.recipient_id == ctx.user.id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    if event_type:
        stmt = stmt.where(Notification.event_type == event_type)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id).offset(pg.offset).limit(pg.page_size)
    ).all()
    items = [
        NotificationOut(
            id=n.id,
            event_type=n.event_type,
            title=n.title,
            body=n.body,
            priority=n.priority.value,
            resource_type=n.resource_type,
            resource_id=n.resource_id,
            link=n.link,
            read_at=n.read_at,
            created_at=n.created_at,
        )
        for n in rows
    ]
    return Page(items=items, total=total, page=pg.page, page_size=pg.page_size)


@router.post("/notifications/{notification_id}/read", tags=["notifications"])
def mark_read(ctx: CtxDep, notification_id: uuid.UUID) -> dict[str, str]:
    n = ctx.db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.workspace_id == ctx.ws_id,
            Notification.recipient_id == ctx.user.id,
        )
    )
    if n is None:
        raise NotFound("Notification not found")
    n.read_at = n.read_at or ctx.now()
    return {"status": "read"}


@router.post("/notifications/read-all", tags=["notifications"])
def mark_all_read(ctx: CtxDep) -> dict[str, int]:
    result = ctx.db.execute(
        update(Notification)
        .where(
            Notification.workspace_id == ctx.ws_id,
            Notification.recipient_id == ctx.user.id,
            Notification.read_at.is_(None),
        )
        .values(read_at=ctx.now())
    )
    return {"updated": result.rowcount or 0}  # type: ignore[attr-defined]


# ---- audit ----------------------------------------------------------------------------------------------
AUDIT_MODELS: dict[str, Any] = {
    "program": Program,
    "obligation": Obligation,
    "obligation_occurrence": ObligationOccurrence,
    "document": Document,
    "document_revision": DocumentRevision,
    "review_request": ReviewRequest,
    "committee": Committee,
    "meeting": Meeting,
    "action": Action,
    "change_request": ChangeRequest,
    "improvement": Improvement,
}


@router.get("/audit/{resource_type}/{resource_id}", response_model=list[AuditEventOut], tags=["audit"])
def record_audit(ctx: CtxDep, resource_type: str, resource_id: uuid.UUID):
    """Timeline for one record; visible only to personas who can see the record itself."""
    model = AUDIT_MODELS.get(resource_type)
    if model is None:
        raise NotFound("Unknown resource type")
    access.ensure_visible(ctx, model, resource_id)
    related = [resource_id]
    if resource_type == "document":
        related += list(
            ctx.db.scalars(
                select(DocumentRevision.id).where(
                    DocumentRevision.document_id == resource_id, access.visible(ctx, DocumentRevision)
                )
            )
        )
    rows = ctx.db.scalars(
        select(AuditEvent)
        .where(AuditEvent.workspace_id == ctx.ws_id, AuditEvent.resource_id.in_(related))
        .order_by(AuditEvent.created_at, AuditEvent.seq)
        .limit(500)
    ).all()
    return [AuditEventOut.model_validate(r) for r in rows]


@router.get("/audit", response_model=Page[AuditEventOut], tags=["audit"])
def search_audit(
    ctx: CtxDep,
    pg: PageDep,
    resource_type: str | None = None,
    action: str | None = Query(default=None, max_length=60),
    actor_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=60, description="Reference code contains"),
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
):
    """Scoped audit search for HSE managers (records in their departments only)."""
    access.require(ctx, "audit.search")
    stmt = select(AuditEvent).where(
        AuditEvent.workspace_id == ctx.ws_id,
        or_(AuditEvent.department_id.in_(list(ctx.scope)), AuditEvent.department_id.is_(None)),
    )
    if resource_type:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    if action:
        stmt = stmt.where(AuditEvent.action.ilike(f"{action}%"))
    if actor_id:
        stmt = stmt.where(AuditEvent.actor_id == actor_id)
    if department_id:
        stmt = stmt.where(AuditEvent.department_id == department_id)
    if q:
        stmt = stmt.where(AuditEvent.resource_code.ilike(f"%{q}%"))
    if from_ or to:
        lo, hi = clock.local_day_bounds_utc(from_ or date(2000, 1, 1), to or ctx.today(), ctx.tz)
        stmt = stmt.where(AuditEvent.created_at >= lo, AuditEvent.created_at < hi)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(
        stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.seq.desc()).offset(pg.offset).limit(pg.page_size)
    ).all()
    return Page(
        items=[AuditEventOut.model_validate(r) for r in rows], total=total, page=pg.page, page_size=pg.page_size
    )


# ---- dashboard, reports, exports ------------------------------------------------------------------------
def _filters(department_id, program_id, owner_id, from_, to) -> metrics.Filters:
    if from_ and to and from_ > to:
        raise ValidationFailed("Period start must be on or before its end", field_errors={"from": "After 'to'"})
    if from_ and to and (to - from_).days > 731:
        raise ValidationFailed("Reporting period is limited to two years", field_errors={"from": "Too long"})
    return metrics.Filters(
        department_id=department_id, program_id=program_id, owner_id=owner_id, period_from=from_, period_to=to
    )


def _check_filter_scope(ctx: Ctx, f: metrics.Filters) -> None:
    if f.department_id and f.department_id not in ctx.scope:
        raise Forbidden("That department is outside your scope.")
    if f.program_id:
        prog = ctx.db.scalar(select(Program).where(Program.id == f.program_id, Program.workspace_id == ctx.ws_id))
        if prog is None or prog.department_id not in ctx.scope:
            raise NotFound("Program not found")


def _dashboard_json(d: metrics.Dashboard) -> dict[str, Any]:
    return {
        "as_of": d.as_of,
        "today": d.today,
        "timezone": d.timezone,
        "period_from": d.period_from,
        "period_to": d.period_to,
        "filters": {
            "department_id": d.filters.department_id,
            "program_id": d.filters.program_id,
            "owner_id": d.filters.owner_id,
        },
        "metrics": [m.__dict__ for m in d.metrics],
        "charts": d.charts,
        "lists": d.lists,
        "notice": "Illustrative internal workflow metrics for fictional demo data. Not a legal compliance assessment.",
    }


@router.get("/dashboard", tags=["reporting"])
def dashboard(
    ctx: CtxDep,
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> dict[str, Any]:
    access.require(ctx, "dashboard.view")
    f = _filters(department_id, program_id, owner_id, from_, to)
    _check_filter_scope(ctx, f)
    return _dashboard_json(metrics.compute(ctx, f))


REPORTS = {
    "obligation-performance": "Obligation performance by program",
    "action-aging": "Open action aging by department",
    "document-review-schedule": "Document review schedule",
    "committee-follow-up": "Committee follow-up actions",
    "change-pipeline": "Change pipeline",
}


def _report(ctx: Ctx, key: str, f: metrics.Filters) -> dict[str, Any]:
    dash_f = f.resolved(ctx.today())
    q = metrics.MetricQueries(ctx, dash_f)
    today = ctx.today()
    db = ctx.db
    if key == "obligation-performance":
        rows = []
        for prog in db.scalars(select(Program).where(*q.programs()).order_by(Program.code)):
            base = [
                *q.occurrences(),
                ObligationOccurrence.program_id == prog.id,
                ObligationOccurrence.due_date >= dash_f.period_from,
                ObligationOccurrence.due_date <= dash_f.period_to,
            ]
            occs = db.scalars(select(ObligationOccurrence).where(*base)).all()
            if not occs:
                continue
            eligible = [o for o in occs if o.status not in (OccurrenceStatus.WAIVED, OccurrenceStatus.CANCELED)]
            accepted = [o for o in eligible if o.status == OccurrenceStatus.ACCEPTED]
            on_time = [
                o for o in accepted if o.accepted_at and clock.local_date_of(o.accepted_at, ctx.tz) <= o.due_date
            ]
            rate = f"{100 * len(accepted) / len(eligible):.1f}%" if eligible else "N/A"
            rows.append(
                {
                    "program": f"{prog.code} {prog.name}",
                    "due_in_period": len(occs),
                    "eligible": len(eligible),
                    "accepted": len(accepted),
                    "accepted_on_time": len(on_time),
                    "pending_or_returned": len(eligible) - len(accepted),
                    "waived_or_canceled": len(occs) - len(eligible),
                    "acceptance_rate": rate,
                    "link": f"/app/programs/{prog.id}",
                }
            )
        definition = (
            "Occurrences due in the period by program. Acceptance rate = accepted / eligible (waived and "
            "canceled excluded). Internal evidence review only; not a legal compliance rating."
        )
    elif key == "action-aging":
        rows = []
        buckets = [
            ("Not yet due", None, -1),
            ("1-14 days overdue", 1, 14),
            ("15-30 days overdue", 15, 30),
            ("31+ days overdue", 31, 100000),
        ]
        for dept in db.scalars(select(Department).where(Department.id.in_(list(ctx.scope))).order_by(Department.name)):
            if dash_f.department_id and dept.id != dash_f.department_id:
                continue
            acts = db.scalars(
                select(Action).where(
                    *q.actions(), Action.department_id == dept.id, Action.status.not_in(list(ACTION_TERMINAL))
                )
            ).all()
            row: dict[str, Any] = {"department": dept.name, "open_actions": len(acts)}
            for label, lo, hi in buckets:
                if lo is None:
                    row[label] = sum(1 for a in acts if a.due_date >= today)
                else:
                    row[label] = sum(1 for a in acts if lo <= (today - a.due_date).days <= hi)
            rows.append(row)
        definition = "Open (not verified/canceled) actions grouped by days past due as of today."
    elif key == "document-review-schedule":
        rows = [
            {
                "document": f"{d.code} {d.title}",
                "owner": d.owner.display_name,
                "status": d.status.value,
                "next_review_date": d.next_review_date,
                "days_until_review": (d.next_review_date - today).days if d.next_review_date else None,
                "link": f"/app/documents/{d.id}",
            }
            for d in db.scalars(
                select(Document)
                .where(*q.documents(), Document.status == "effective")
                .order_by(Document.next_review_date.nulls_last())
            )
        ]
        definition = "Effective documents ordered by next review date; negative days mean the review is overdue."
    elif key == "committee-follow-up":
        rows = []
        for a, dec, m in db.execute(
            select(Action, MeetingDecision, Meeting)
            .join(MeetingDecision, MeetingDecision.id == Action.meeting_decision_id)
            .join(Meeting, Meeting.id == MeetingDecision.meeting_id)
            .where(*q.actions(), access.visible(ctx, Meeting))
            .order_by(Action.due_date)
        ):
            rows.append(
                {
                    "action": f"{a.code} {a.title}",
                    "decision": dec.code,
                    "meeting": m.title,
                    "assignee": a.assignee.display_name,
                    "due_date": a.due_date,
                    "status": a.status.value,
                    "overdue": a.status not in ACTION_TERMINAL and a.due_date < today,
                    "link": f"/app/actions/{a.id}",
                }
            )
        definition = "Actions raised from committee meeting decisions, with their source decision and meeting."
    elif key == "change-pipeline":
        rows = [
            {
                "change": f"{c.code} {c.title}",
                "status": c.status.value,
                "owner": c.owner.display_name,
                "target_date": c.target_date,
                "effectiveness_due": c.effectiveness_due_date,
                "link": f"/app/changes/{c.id}",
            }
            for c in db.scalars(select(ChangeRequest).where(*q.changes()).order_by(ChangeRequest.code))
        ]
        definition = "All change requests in scope with their current lifecycle status (as of now)."
    else:
        raise NotFound("Unknown report")
    return {
        "key": key,
        "title": REPORTS[key],
        "definition": definition,
        "generated_at": ctx.now(),
        "period_from": dash_f.period_from,
        "period_to": dash_f.period_to,
        "rows": rows,
    }


@router.get("/reports", tags=["reporting"])
def list_reports(ctx: CtxDep) -> list[dict[str, str]]:
    access.require(ctx, "reports.view")
    return [{"key": k, "title": v} for k, v in REPORTS.items()]


def _csv_cell(v: Any) -> Any:
    if isinstance(v, str):
        v = safe_text(v)
        if v.startswith(FORMULA_TRIGGERS):
            return "'" + v  # CSV has no cell types: neutralize formula-like text
    return v


@router.get("/reports/{report_key}", tags=["reporting"])
def report(
    ctx: CtxDep,
    report_key: str,
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    format: Literal["json", "csv"] = "json",
) -> Any:
    access.require(ctx, "reports.view")
    f = _filters(department_id, program_id, owner_id, from_, to)
    _check_filter_scope(ctx, f)
    data = _report(ctx, report_key, f)
    if format == "json":
        return data
    buf = io.StringIO()
    rows = data["rows"]
    if rows:
        cols = [c for c in rows[0] if c != "link"]
        writer = csv.writer(buf)
        writer.writerow(cols)
        for r in rows:
            writer.writerow([_csv_cell(r[c]) for c in cols])
    else:
        buf.write("No rows match the selected filters.\n")
    name = f"safetypulse-{report_key}-{ctx.today().isoformat()}.csv"
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get(
    "/exports/management-workbook",
    tags=["reporting"],
    responses={200: {"content": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}}}},
)
def management_workbook(
    ctx: CtxDep,
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
):
    access.require(ctx, "exports.workbook")
    f = _filters(department_id, program_id, owner_id, from_, to)
    _check_filter_scope(ctx, f)
    s = get_settings()
    rate_limit(
        ctx.db,
        f"exports:{ctx.ws_id}",
        s.demo_max_exports_per_hour,
        timedelta(hours=1),
        f"Export limit reached ({s.demo_max_exports_per_hour} per hour). Try again later.",
    )
    content, counts, dash = build_workbook(ctx, f)
    audit(
        ctx,
        "export",
        "workspace",
        ctx.workspace,
        after={"rows": counts, "period_from": dash.period_from.isoformat(), "period_to": dash.period_to.isoformat()},
    )
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename_for(ctx.today())}"',
            "Cache-Control": "no-store",
            "X-Row-Counts": ",".join(f"{k}={v}" for k, v in counts.items()),
        },
    )


# ---- search -----------------------------------------------------------------------------------------------
@router.get("/search", tags=["search"])
def search(ctx: CtxDep, q: str = Query(min_length=2, max_length=80)) -> dict[str, Any]:
    """Search across records the current persona may see (same visibility rules as each register)."""
    like = f"%{q.strip()}%"
    results: list[dict[str, Any]] = []

    def add(kind: str, model: Any, cols: list[Any], label: Any, link: str, capability: str | None = None) -> None:
        if capability and not access.can(ctx, capability):
            return
        for row in ctx.db.scalars(
            select(model)
            .where(access.scoped(ctx, model), or_(*[c.ilike(like) for c in cols]))
            .order_by(model.code)
            .limit(5)
        ):
            results.append(
                {"type": kind, "id": str(row.id), "code": row.code, "title": label(row), "link": link.format(id=row.id)}
            )

    for ref in ctx.db.scalars(
        select(ExternalReference)
        .where(
            access.scoped(ctx, ExternalReference),
            or_(ExternalReference.title.ilike(like), ExternalReference.code.ilike(like)),
        )
        .limit(5)
    ):
        case = ctx.db.scalar(select(ImprovementCase).where(ImprovementCase.external_reference_id == ref.id))
        if case is not None:
            link = cases.case_out(ctx, case).link
            results.append({"type": "reference", "id": str(ref.id), "code": ref.code, "title": ref.title, "link": link})
    add("program", Program, [Program.name, Program.code], lambda r: r.name, "/app/programs/{id}")
    add(
        "obligation",
        Obligation,
        [Obligation.title, Obligation.code],
        lambda r: r.title,
        "/app/obligations/{id}",
        "obligations.view",
    )
    add("document", Document, [Document.title, Document.code], lambda r: r.title, "/app/documents/{id}")
    add(
        "review",
        ReviewRequest,
        [ReviewRequest.title, ReviewRequest.code],
        lambda r: r.title,
        "/app/reviews/{id}",
        "reviews.view",
    )
    add(
        "committee",
        Committee,
        [Committee.name, Committee.code],
        lambda r: r.name,
        "/app/committees/{id}",
        "committees.view",
    )
    add("meeting", Meeting, [Meeting.title, Meeting.code], lambda r: r.title, "/app/meetings/{id}", "committees.view")
    add("action", Action, [Action.title, Action.code], lambda r: r.title, "/app/actions/{id}", "actions.view")
    add(
        "change",
        ChangeRequest,
        [ChangeRequest.title, ChangeRequest.code],
        lambda r: r.title,
        "/app/changes/{id}",
        "changes.view",
    )
    add(
        "improvement",
        Improvement,
        [Improvement.title, Improvement.code],
        lambda r: r.title,
        "/app/improvements/{id}",
        "improvements.view",
    )
    return {"q": q, "results": results}
