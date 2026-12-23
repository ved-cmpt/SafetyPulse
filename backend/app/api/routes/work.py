from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import func, or_, select

from app.api import serializers as S
from app.api.deps import CtxDep, PageDep
from app.core import clock
from app.core.errors import ValidationFailed
from app.models import (
    Action,
    ActionEvent,
    ChangeAffectedProgram,
    ChangeRequest,
    ChangeVersion,
    Department,
    Document,
    DocumentRevision,
    Improvement,
    Program,
    ReviewRequest,
)
from app.models.enums import (
    ACTION_TERMINAL,
    ActionSource,
    ActionStatus,
    ChangeStatus,
    ImprovementStatus,
    Priority,
)
from app.schemas.common import DeptRef, Page, ProgramRef
from app.schemas.work import (
    ActionCreate,
    ActionDetail,
    ActionEventOut,
    ActionOut,
    ActionSubmissionOut,
    ActionTransition,
    ActionUpdate,
    AffectedDocOut,
    ChangeCreate,
    ChangeDetail,
    ChangeOut,
    ChangeTransition,
    ChangeUpdate,
    ChangeVersionCreate,
    ChangeVersionOut,
    ImprovementCreate,
    ImprovementDetail,
    ImprovementOut,
    ImprovementTransition,
    ImprovementUpdate,
    MeasurementIn,
    MeasurementOut,
    ReviewBrief,
)
from app.services import access
from app.services import actions as action_service
from app.services import changes as change_service
from app.services import improvements as improvement_service

router = APIRouter(tags=["actions, changes & improvements"])


def _like(q: str) -> str:
    return f"%{q.strip().replace('%', r'\%').replace('_', r'\_')}%"


# ---- actions ------------------------------------------------------------------------------------------
@router.get("/actions", response_model=Page[ActionOut])
def list_actions(
    ctx: CtxDep,
    pg: PageDep,
    q: str | None = Query(default=None, max_length=100),
    status_: Annotated[str | None, Query(alias="status", description="status value, overdue, open_all or mine")] = None,
    due: str | None = Query(default=None, pattern="^(upcoming|overdue)$"),
    source_type: ActionSource | None = None,
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = Query(default=None, description="Assignee"),
    priority: Priority | None = None,
    change_id: uuid.UUID | None = None,
    improvement_id: uuid.UUID | None = None,
    meeting_decision_id: uuid.UUID | None = None,
    created_from: date | None = None,
    created_to: date | None = None,
    from_: Annotated[date | None, Query(alias="from", description="Due on or after")] = None,
    to: Annotated[date | None, Query(description="Due on or before")] = None,
    sort: str = Query(default="due_date", pattern="^(due_date|-due_date|code|-created_at)$"),
):
    access.require(ctx, "actions.view")
    today = ctx.today()
    stmt = select(Action).where(access.scoped(ctx, Action))
    open_clause = Action.status.not_in(list(ACTION_TERMINAL))
    if status_ == "overdue" or due == "overdue":
        stmt = stmt.where(open_clause, Action.due_date < today)
    elif status_ == "open_all":
        stmt = stmt.where(open_clause)
    elif status_ == "mine":
        stmt = stmt.where(or_(Action.assignee_id == ctx.user.id, Action.verifier_id == ctx.user.id))
    elif status_:
        try:
            stmt = stmt.where(Action.status == ActionStatus(status_))
        except ValueError as exc:
            raise ValidationFailed("Unknown status filter", field_errors={"status": "Unknown filter"}) from exc
    if due == "upcoming":
        stmt = stmt.where(open_clause, Action.due_date >= today, Action.due_date <= today + timedelta(days=14))
    for col, val in (
        (Action.source_type, source_type),
        (Action.department_id, department_id),
        (Action.program_id, program_id),
        (Action.assignee_id, owner_id),
        (Action.priority, priority),
        (Action.change_request_id, change_id),
        (Action.improvement_id, improvement_id),
        (Action.meeting_decision_id, meeting_decision_id),
    ):
        if val is not None:
            stmt = stmt.where(col == val)
    if created_from or created_to:
        lo, hi = clock.local_day_bounds_utc(created_from or date(2000, 1, 1), created_to or today, ctx.tz)
        stmt = stmt.where(Action.created_at >= lo, Action.created_at < hi)
    if from_:
        stmt = stmt.where(Action.due_date >= from_)
    if to:
        stmt = stmt.where(Action.due_date <= to)
    if q:
        stmt = stmt.where(
            or_(Action.title.ilike(_like(q)), Action.code.ilike(_like(q)), Action.external_reference.ilike(_like(q)))
        )
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = {
        "due_date": Action.due_date,
        "-due_date": Action.due_date.desc(),
        "code": Action.code,
        "-created_at": Action.created_at.desc(),
    }[sort]
    rows = ctx.db.scalars(stmt.order_by(order, Action.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page(items=S.actions_out(ctx, rows), total=total, page=pg.page, page_size=pg.page_size)


def _action_detail(ctx, action: Action) -> ActionDetail:
    action = S.fresh(ctx, action)
    base = S.actions_out(ctx, [action])[0]
    events = ctx.db.scalars(
        select(ActionEvent).where(ActionEvent.action_id == action.id).order_by(ActionEvent.created_at, ActionEvent.seq)
    ).all()
    return ActionDetail(
        **base.model_dump(),
        events=[ActionEventOut.model_validate(e) for e in events],
        submissions=[ActionSubmissionOut.model_validate(s) for s in action.submissions],
    )


@router.post("/actions", response_model=ActionDetail, status_code=status.HTTP_201_CREATED)
def create_action(ctx: CtxDep, data: ActionCreate):
    return _action_detail(ctx, action_service.create_action(ctx, data))


@router.get("/actions/{action_id}", response_model=ActionDetail)
def get_action(ctx: CtxDep, action_id: uuid.UUID):
    return _action_detail(ctx, action_service.get_action(ctx, action_id))


@router.patch("/actions/{action_id}", response_model=ActionDetail)
def update_action(ctx: CtxDep, action_id: uuid.UUID, data: ActionUpdate):
    return _action_detail(ctx, action_service.update_action(ctx, action_id, data))


@router.post("/actions/{action_id}/transitions", response_model=ActionDetail)
def transition_action(ctx: CtxDep, action_id: uuid.UUID, data: ActionTransition):
    return _action_detail(ctx, action_service.transition_action(ctx, action_id, data))


# ---- changes --------------------------------------------------------------------------------------------
def change_version_out(ctx, v: ChangeVersion) -> ChangeVersionOut:
    simple = {
        k: getattr(v, k)
        for k in ChangeVersionOut.model_fields
        if k not in ("affected_documents", "affected_programs", "affected_departments")
    }
    out = ChangeVersionOut(**simple)
    change = ctx.db.get(ChangeRequest, v.change_id)
    docs = []
    for d in v.affected_documents:
        doc = ctx.db.get(Document, d.document_id)
        linked = ctx.db.scalar(
            select(DocumentRevision)
            .where(DocumentRevision.document_id == d.document_id, DocumentRevision.change_request_id == change.id)
            .order_by(DocumentRevision.revision_number.desc())
            .limit(1)
        )
        docs.append(
            AffectedDocOut(
                document_id=doc.id,
                code=doc.code,
                title=doc.title,
                requires_revision=d.requires_revision,
                linked_revision_id=linked.id if linked else None,
                linked_revision_label=linked.version_label if linked else None,
                linked_revision_status=linked.status.value if linked else None,
            )
        )
    out.affected_documents = docs
    prog_ids = [p.program_id for p in v.affected_programs]
    out.affected_programs = (
        [ProgramRef.model_validate(p) for p in ctx.db.scalars(select(Program).where(Program.id.in_(prog_ids)))]
        if prog_ids
        else []
    )
    dept_ids = [d.department_id for d in v.affected_departments]
    out.affected_departments = (
        [DeptRef.model_validate(d) for d in ctx.db.scalars(select(Department).where(Department.id.in_(dept_ids)))]
        if dept_ids
        else []
    )
    return out


def _change_detail(ctx, change: ChangeRequest) -> ChangeDetail:
    change = S.fresh(ctx, change)
    base = S.changes_out(ctx, [change])[0]
    versions = ctx.db.scalars(
        select(ChangeVersion).where(ChangeVersion.change_id == change.id).order_by(ChangeVersion.version_number.desc())
    ).all()
    acts = ctx.db.scalars(select(Action).where(Action.change_request_id == change.id).order_by(Action.code)).all()
    revs = ctx.db.execute(
        select(ReviewRequest, ChangeVersion.version_number)
        .join(ChangeVersion, ChangeVersion.id == ReviewRequest.change_version_id)
        .where(ChangeVersion.change_id == change.id)
        .order_by(ReviewRequest.round_number.desc())
    ).all()
    return ChangeDetail(
        **base.model_dump(),
        versions=[change_version_out(ctx, v) for v in versions],
        actions=S.action_briefs(acts),
        related_action=S.related_action(ctx, change),
        reviews=[
            ReviewBrief(
                id=r.id,
                code=r.code,
                round_number=r.round_number,
                status=r.status.value,
                version_number=n,
                due_date=r.due_date,
            )
            for r, n in revs
        ],
        closure=change_service.closure_check(ctx, change)
        if change.status in (ChangeStatus.IMPLEMENTATION, ChangeStatus.EFFECTIVENESS_REVIEW, ChangeStatus.CLOSED)
        else None,
    )


@router.get("/changes", response_model=Page[ChangeOut])
def list_changes(
    ctx: CtxDep,
    pg: PageDep,
    q: str | None = Query(default=None, max_length=100),
    status_: Annotated[ChangeStatus | None, Query(alias="status")] = None,
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    open_only: bool = False,
):
    access.require(ctx, "changes.view")
    stmt = select(ChangeRequest).where(access.scoped(ctx, ChangeRequest))
    if q:
        stmt = stmt.where(or_(ChangeRequest.title.ilike(_like(q)), ChangeRequest.code.ilike(_like(q))))
    if status_:
        stmt = stmt.where(ChangeRequest.status == status_)
    if open_only:
        stmt = stmt.where(
            ChangeRequest.status.not_in([ChangeStatus.CLOSED, ChangeStatus.WITHDRAWN, ChangeStatus.REJECTED])
        )
    if department_id:
        stmt = stmt.where(ChangeRequest.department_id == department_id)
    if owner_id:
        stmt = stmt.where(ChangeRequest.owner_id == owner_id)
    if program_id:
        stmt = stmt.where(
            select(ChangeAffectedProgram.id)
            .join(ChangeVersion, ChangeVersion.id == ChangeAffectedProgram.change_version_id)
            .where(ChangeVersion.change_id == ChangeRequest.id, ChangeAffectedProgram.program_id == program_id)
            .exists()
        )
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(
        stmt.order_by(ChangeRequest.code, ChangeRequest.id).offset(pg.offset).limit(pg.page_size)
    ).all()
    return Page(items=S.changes_out(ctx, rows), total=total, page=pg.page, page_size=pg.page_size)


@router.post("/changes", response_model=ChangeDetail, status_code=status.HTTP_201_CREATED)
def create_change(ctx: CtxDep, data: ChangeCreate):
    return _change_detail(ctx, change_service.create_change(ctx, data))


@router.get("/changes/{change_id}", response_model=ChangeDetail)
def get_change(ctx: CtxDep, change_id: uuid.UUID):
    return _change_detail(ctx, change_service.get_change(ctx, change_id))


@router.patch("/changes/{change_id}", response_model=ChangeDetail)
def update_change(ctx: CtxDep, change_id: uuid.UUID, data: ChangeUpdate):
    """Draft only."""
    return _change_detail(ctx, change_service.update_change(ctx, change_id, data))


@router.post("/changes/{change_id}/versions", response_model=ChangeDetail, status_code=status.HTTP_201_CREATED)
def create_change_version(ctx: CtxDep, change_id: uuid.UUID, data: ChangeVersionCreate):
    return _change_detail(ctx, change_service.create_version(ctx, change_id, data))


@router.post("/changes/{change_id}/transitions", response_model=ChangeDetail)
def transition_change(ctx: CtxDep, change_id: uuid.UUID, data: ChangeTransition):
    return _change_detail(ctx, change_service.transition_change(ctx, change_id, data))


# ---- improvements ---------------------------------------------------------------------------------------
def _improvement_detail(ctx, imp: Improvement) -> ImprovementDetail:
    imp = S.fresh(ctx, imp)
    base = S.improvements_out([imp])[0]
    acts = ctx.db.scalars(select(Action).where(Action.improvement_id == imp.id).order_by(Action.code)).all()
    return ImprovementDetail(
        **base.model_dump(),
        measurements=[MeasurementOut.model_validate(m) for m in imp.measurements],
        actions=S.action_briefs(acts),
    )


@router.get("/improvements", response_model=Page[ImprovementOut])
def list_improvements(
    ctx: CtxDep,
    pg: PageDep,
    q: str | None = Query(default=None, max_length=100),
    status_: Annotated[ImprovementStatus | None, Query(alias="status")] = None,
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
):
    access.require(ctx, "improvements.view")
    stmt = select(Improvement).where(access.scoped(ctx, Improvement))
    if q:
        stmt = stmt.where(or_(Improvement.title.ilike(_like(q)), Improvement.code.ilike(_like(q))))
    for col, val in (
        (Improvement.status, status_),
        (Improvement.department_id, department_id),
        (Improvement.program_id, program_id),
        (Improvement.owner_id, owner_id),
    ):
        if val is not None:
            stmt = stmt.where(col == val)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(stmt.order_by(Improvement.code, Improvement.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page(items=S.improvements_out(rows), total=total, page=pg.page, page_size=pg.page_size)


@router.post("/improvements", response_model=ImprovementDetail, status_code=status.HTTP_201_CREATED)
def create_improvement(ctx: CtxDep, data: ImprovementCreate):
    return _improvement_detail(ctx, improvement_service.create_improvement(ctx, data))


@router.get("/improvements/{improvement_id}", response_model=ImprovementDetail)
def get_improvement(ctx: CtxDep, improvement_id: uuid.UUID):
    return _improvement_detail(ctx, improvement_service.get_improvement(ctx, improvement_id))


@router.patch("/improvements/{improvement_id}", response_model=ImprovementDetail)
def update_improvement(ctx: CtxDep, improvement_id: uuid.UUID, data: ImprovementUpdate):
    return _improvement_detail(ctx, improvement_service.update_improvement(ctx, improvement_id, data))


@router.post(
    "/improvements/{improvement_id}/measurements", response_model=ImprovementDetail, status_code=status.HTTP_201_CREATED
)
def add_measurement(ctx: CtxDep, improvement_id: uuid.UUID, data: MeasurementIn):
    improvement_service.add_measurement(ctx, improvement_id, data)
    ctx.db.expire_all()
    return _improvement_detail(ctx, improvement_service.get_improvement(ctx, improvement_id))


@router.post("/improvements/{improvement_id}/transitions", response_model=ImprovementDetail)
def transition_improvement(ctx: CtxDep, improvement_id: uuid.UUID, data: ImprovementTransition):
    return _improvement_detail(ctx, improvement_service.transition_improvement(ctx, improvement_id, data))
