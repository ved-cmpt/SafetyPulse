from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import func, or_, select

from app.api import serializers as S
from app.api.deps import CtxDep, PageDep
from app.core.errors import ValidationFailed
from app.models import Obligation, ObligationOccurrence, Program, ProgramReview
from app.models.enums import (
    OCCURRENCE_TERMINAL,
    OccurrenceStatus,
    Priority,
    ProgramCategory,
    ProgramStatus,
    Recurrence,
)
from app.schemas.common import Page
from app.schemas.programs import (
    EvidenceIn,
    ObligationCreate,
    ObligationOut,
    ObligationUpdate,
    OccurrenceDetail,
    OccurrenceOut,
    OccurrenceTransition,
    ProgramCreate,
    ProgramOut,
    ProgramReviewIn,
    ProgramReviewOut,
    ProgramTransition,
    ProgramUpdate,
)
from app.services import access
from app.services import obligations as obligation_service
from app.services import programs as program_service

router = APIRouter(tags=["programs & obligations"])


def _like(q: str) -> str:
    return f"%{q.strip().replace('%', r'\%').replace('_', r'\_')}%"


# ---- programs -------------------------------------------------------------------------------------
@router.get("/programs", response_model=Page[ProgramOut])
def list_programs(
    ctx: CtxDep,
    pg: PageDep,
    q: str | None = Query(default=None, max_length=100),
    status_: Annotated[ProgramStatus | None, Query(alias="status")] = None,
    category: ProgramCategory | None = None,
    department_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    review_due: int | None = Query(default=None, ge=0, le=365, description="Next review within N days (or overdue)"),
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    sort: str = Query(default="code", pattern="^(code|name|next_review_date|status)$"),
):
    stmt = select(Program).where(access.scoped(ctx, Program))
    if q:
        stmt = stmt.where(
            or_(Program.name.ilike(_like(q)), Program.code.ilike(_like(q)), Program.description.ilike(_like(q)))
        )
    if status_ == ProgramStatus.ACTIVE:
        stmt = stmt.where(Program.status.in_([ProgramStatus.ACTIVE, ProgramStatus.UNDER_REVIEW]))
    elif status_:
        stmt = stmt.where(Program.status == status_)
    if category:
        stmt = stmt.where(Program.category == category)
    if department_id:
        stmt = stmt.where(Program.department_id == department_id)
    if owner_id:
        stmt = stmt.where(Program.owner_id == owner_id)
    if program_id:
        stmt = stmt.where(Program.id == program_id)
    if review_due is not None:
        stmt = stmt.where(
            Program.next_review_date <= ctx.today() + timedelta(days=review_due),
            Program.status.in_([ProgramStatus.ACTIVE, ProgramStatus.UNDER_REVIEW]),
        )
    if from_:
        stmt = stmt.where(Program.next_review_date >= from_)
    if to:
        stmt = stmt.where(Program.next_review_date <= to)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = getattr(Program, sort)
    rows = ctx.db.scalars(stmt.order_by(order.nulls_last(), Program.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page(items=S.programs_out(ctx, rows), total=total, page=pg.page, page_size=pg.page_size)


@router.post("/programs", response_model=ProgramOut, status_code=status.HTTP_201_CREATED)
def create_program(ctx: CtxDep, data: ProgramCreate):
    return S.programs_out(ctx, [program_service.create_program(ctx, data)])[0]


@router.get("/programs/{program_id}", response_model=ProgramOut)
def get_program(ctx: CtxDep, program_id: uuid.UUID):
    return S.programs_out(ctx, [program_service.get_program(ctx, program_id)])[0]


@router.patch("/programs/{program_id}", response_model=ProgramOut)
def update_program(ctx: CtxDep, program_id: uuid.UUID, data: ProgramUpdate):
    return S.programs_out(ctx, [program_service.update_program(ctx, program_id, data)])[0]


@router.post("/programs/{program_id}/transitions", response_model=ProgramOut)
def transition_program(ctx: CtxDep, program_id: uuid.UUID, data: ProgramTransition):
    return S.programs_out(ctx, [program_service.transition_program(ctx, program_id, data)])[0]


@router.get("/programs/{program_id}/reviews", response_model=list[ProgramReviewOut])
def list_program_reviews(ctx: CtxDep, program_id: uuid.UUID):
    program_service.get_program(ctx, program_id)
    rows = ctx.db.scalars(
        select(ProgramReview).where(ProgramReview.program_id == program_id).order_by(ProgramReview.period_end.desc())
    ).all()
    return S.program_reviews_out(rows)


@router.post("/programs/{program_id}/reviews", response_model=ProgramReviewOut, status_code=status.HTTP_201_CREATED)
def create_program_review(ctx: CtxDep, program_id: uuid.UUID, data: ProgramReviewIn):
    return ProgramReviewOut.model_validate(program_service.create_program_review(ctx, program_id, data))


# ---- obligations ---------------------------------------------------------------------------------
@router.get("/obligations", response_model=Page[ObligationOut])
def list_obligations(
    ctx: CtxDep,
    pg: PageDep,
    q: str | None = Query(default=None, max_length=100),
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    recurrence: Recurrence | None = None,
    priority: Priority | None = None,
    active: bool | None = None,
):
    access.require(ctx, "obligations.view")
    stmt = select(Obligation).where(access.scoped(ctx, Obligation))
    if q:
        stmt = stmt.where(or_(Obligation.title.ilike(_like(q)), Obligation.code.ilike(_like(q))))
    for col, val in (
        (Obligation.department_id, department_id),
        (Obligation.program_id, program_id),
        (Obligation.owner_id, owner_id),
        (Obligation.recurrence, recurrence),
        (Obligation.priority, priority),
        (Obligation.is_active, active),
    ):
        if val is not None:
            stmt = stmt.where(col == val)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(stmt.order_by(Obligation.code, Obligation.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page(items=S.obligations_out(ctx, rows), total=total, page=pg.page, page_size=pg.page_size)


@router.post("/obligations", response_model=ObligationOut, status_code=status.HTTP_201_CREATED)
def create_obligation(ctx: CtxDep, data: ObligationCreate):
    return S.obligations_out(ctx, [obligation_service.create_obligation(ctx, data)])[0]


@router.get("/obligations/{obligation_id}", response_model=ObligationOut)
def get_obligation(ctx: CtxDep, obligation_id: uuid.UUID):
    return S.obligations_out(ctx, [obligation_service.get_obligation(ctx, obligation_id)])[0]


@router.patch("/obligations/{obligation_id}", response_model=ObligationOut)
def update_obligation(ctx: CtxDep, obligation_id: uuid.UUID, data: ObligationUpdate):
    return S.obligations_out(ctx, [obligation_service.update_obligation(ctx, obligation_id, data)])[0]


OCC_STATUS_FILTERS = {"outstanding", "overdue", "upcoming", "missing_evidence", *[s.value for s in OccurrenceStatus]}


def occurrence_query(ctx, *, status_filter, department_id, program_id, owner_id, obligation_id, due_from, due_to, q):
    stmt = (
        select(ObligationOccurrence)
        .join(Obligation, Obligation.id == ObligationOccurrence.obligation_id)
        .where(access.scoped(ctx, ObligationOccurrence))
    )
    today = ctx.today()
    nonterminal = ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL))
    if status_filter:
        if status_filter not in OCC_STATUS_FILTERS:
            raise ValidationFailed("Unknown status filter", field_errors={"status": "Unknown filter"})
        if status_filter == "outstanding":
            stmt = stmt.where(nonterminal)
        elif status_filter == "overdue":
            stmt = stmt.where(nonterminal, ObligationOccurrence.due_date < today)
        elif status_filter == "upcoming":
            stmt = stmt.where(nonterminal, ObligationOccurrence.due_date >= today)
        elif status_filter == "missing_evidence":
            stmt = stmt.where(
                ObligationOccurrence.status.in_(
                    [OccurrenceStatus.NOT_STARTED, OccurrenceStatus.IN_PROGRESS, OccurrenceStatus.RETURNED]
                ),
                ObligationOccurrence.due_date <= today + timedelta(days=14),
            )
        else:
            stmt = stmt.where(ObligationOccurrence.status == status_filter)
    for col, val in (
        (ObligationOccurrence.department_id, department_id),
        (ObligationOccurrence.program_id, program_id),
        (Obligation.owner_id, owner_id),
        (ObligationOccurrence.obligation_id, obligation_id),
    ):
        if val is not None:
            stmt = stmt.where(col == val)
    if due_from:
        stmt = stmt.where(ObligationOccurrence.due_date >= due_from)
    if due_to:
        stmt = stmt.where(ObligationOccurrence.due_date <= due_to)
    if q:
        stmt = stmt.where(or_(Obligation.title.ilike(_like(q)), ObligationOccurrence.code.ilike(_like(q))))
    return stmt


@router.get("/obligation-occurrences", response_model=Page[OccurrenceOut])
def list_occurrences(
    ctx: CtxDep,
    pg: PageDep,
    status_: Annotated[
        str | None, Query(alias="status", description="status value or outstanding|overdue|upcoming|missing_evidence")
    ] = None,
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    obligation_id: uuid.UUID | None = None,
    from_: Annotated[date | None, Query(alias="from", description="Due date on or after")] = None,
    to: Annotated[date | None, Query(description="Due date on or before")] = None,
    due_from: date | None = None,
    due_to: date | None = None,
    q: str | None = Query(default=None, max_length=100),
    sort: str = Query(default="due_date", pattern="^(due_date|-due_date|code)$"),
):
    access.require(ctx, "obligations.view")
    stmt = occurrence_query(
        ctx,
        status_filter=status_,
        department_id=department_id,
        program_id=program_id,
        owner_id=owner_id,
        obligation_id=obligation_id,
        due_from=due_from or from_,
        due_to=due_to or to,
        q=q,
    )
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = {
        "due_date": ObligationOccurrence.due_date,
        "-due_date": ObligationOccurrence.due_date.desc(),
        "code": ObligationOccurrence.code,
    }[sort]
    rows = ctx.db.scalars(stmt.order_by(order, ObligationOccurrence.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page(items=[S.occurrence_out(ctx, o) for o in rows], total=total, page=pg.page, page_size=pg.page_size)


@router.get("/obligation-occurrences/{occurrence_id}", response_model=OccurrenceDetail)
def get_occurrence(ctx: CtxDep, occurrence_id: uuid.UUID):
    return S.occurrence_detail(ctx, obligation_service.get_occurrence(ctx, occurrence_id))


@router.post(
    "/obligation-occurrences/{occurrence_id}/evidence",
    response_model=OccurrenceDetail,
    status_code=status.HTTP_201_CREATED,
)
def submit_evidence(ctx: CtxDep, occurrence_id: uuid.UUID, data: EvidenceIn):
    return S.occurrence_detail(ctx, obligation_service.submit_evidence(ctx, occurrence_id, data))


@router.post("/obligation-occurrences/{occurrence_id}/transitions", response_model=OccurrenceDetail)
def transition_occurrence(ctx: CtxDep, occurrence_id: uuid.UUID, data: OccurrenceTransition):
    return S.occurrence_detail(ctx, obligation_service.transition_occurrence(ctx, occurrence_id, data))
