from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import func, or_, select

from app.api import serializers as S
from app.api.deps import CtxDep, PageDep
from app.core import clock
from app.models import (
    Action,
    AgendaItem,
    Committee,
    Meeting,
    MeetingAttendee,
    MeetingDecision,
    MinutesRevision,
    User,
)
from app.models.enums import CommitteeStatus, MeetingStatus
from app.schemas.common import Page, UserRef
from app.schemas.work import (
    AgendaItemOut,
    AgendaUpdateIn,
    AttendeeOut,
    CommitteeCreate,
    CommitteeOut,
    CommitteeUpdate,
    MeetingCreate,
    MeetingDecisionIn,
    MeetingDecisionOut,
    MeetingDetail,
    MeetingOut,
    MeetingTransition,
    MeetingUpdate,
    MinutesIn,
    MinutesOut,
)
from app.services import access
from app.services import committees as committee_service

router = APIRouter(tags=["committees & meetings"])


@router.get("/committees", response_model=Page[CommitteeOut])
def list_committees(
    ctx: CtxDep,
    pg: PageDep,
    q: str | None = Query(default=None, max_length=100),
    status_: Annotated[CommitteeStatus | None, Query(alias="status")] = None,
    department_id: uuid.UUID | None = None,
):
    access.require(ctx, "committees.view")
    stmt = select(Committee).where(access.scoped(ctx, Committee))
    if q:
        stmt = stmt.where(or_(Committee.name.ilike(f"%{q}%"), Committee.code.ilike(f"%{q}%")))
    if status_:
        stmt = stmt.where(Committee.status == status_)
    if department_id:
        stmt = stmt.where(Committee.department_id == department_id)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(stmt.order_by(Committee.code, Committee.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page(items=S.committees_out(ctx, rows), total=total, page=pg.page, page_size=pg.page_size)


@router.post("/committees", response_model=CommitteeOut, status_code=status.HTTP_201_CREATED)
def create_committee(ctx: CtxDep, data: CommitteeCreate):
    return S.committees_out(ctx, [committee_service.create_committee(ctx, data)])[0]


@router.get("/committees/{committee_id}", response_model=CommitteeOut)
def get_committee(ctx: CtxDep, committee_id: uuid.UUID):
    return S.committees_out(ctx, [committee_service.get_committee(ctx, committee_id)])[0]


@router.patch("/committees/{committee_id}", response_model=CommitteeOut)
def update_committee(ctx: CtxDep, committee_id: uuid.UUID, data: CommitteeUpdate):
    return S.committees_out(ctx, [committee_service.update_committee(ctx, committee_id, data)])[0]


@router.get("/meetings", response_model=Page[MeetingOut])
def list_meetings(
    ctx: CtxDep,
    pg: PageDep,
    committee_id: uuid.UUID | None = None,
    status_: Annotated[MeetingStatus | None, Query(alias="status")] = None,
    department_id: uuid.UUID | None = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    upcoming: bool | None = None,
    sort: str = Query(default="-scheduled_start", pattern="^(scheduled_start|-scheduled_start)$"),
):
    access.require(ctx, "committees.view")
    stmt = select(Meeting).where(access.scoped(ctx, Meeting))
    if committee_id:
        stmt = stmt.where(Meeting.committee_id == committee_id)
    if status_:
        stmt = stmt.where(Meeting.status == status_)
    if department_id:
        stmt = stmt.where(Meeting.department_id == department_id)
    if from_ or to:
        lo, hi = clock.local_day_bounds_utc(from_ or date(2000, 1, 1), to or date(2100, 1, 1), ctx.tz)
        stmt = stmt.where(Meeting.scheduled_start >= lo, Meeting.scheduled_start < hi)
    if upcoming is True:
        stmt = stmt.where(Meeting.scheduled_start >= ctx.now())
    order = Meeting.scheduled_start if sort == "scheduled_start" else Meeting.scheduled_start.desc()
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(stmt.order_by(order, Meeting.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page(items=S.meetings_out(ctx, rows), total=total, page=pg.page, page_size=pg.page_size)


def _meeting_detail(ctx, meeting: Meeting) -> MeetingDetail:
    meeting = S.fresh(ctx, meeting)
    base = S.meetings_out(ctx, [meeting])[0]
    attendees = ctx.db.scalars(select(MeetingAttendee).where(MeetingAttendee.meeting_id == meeting.id)).all()
    agenda = ctx.db.scalars(
        select(AgendaItem).where(AgendaItem.meeting_id == meeting.id).order_by(AgendaItem.sequence)
    ).all()
    minutes = ctx.db.scalars(
        select(MinutesRevision)
        .where(MinutesRevision.meeting_id == meeting.id)
        .order_by(MinutesRevision.revision_number.desc())
    ).all()
    decisions = ctx.db.scalars(
        select(MeetingDecision)
        .where(MeetingDecision.meeting_id == meeting.id)
        .order_by(MeetingDecision.created_at, MeetingDecision.code)
    ).all()
    dec_ids = [d.id for d in decisions]
    acts_by_dec: dict[uuid.UUID, list[Action]] = {}
    if dec_ids:
        for a in ctx.db.scalars(select(Action).where(Action.meeting_decision_id.in_(dec_ids)).order_by(Action.code)):
            acts_by_dec.setdefault(a.meeting_decision_id, []).append(a)  # type: ignore[arg-type]
    dec_out = []
    for d in decisions:
        o = MeetingDecisionOut.model_validate(d)
        o.actions = S.action_briefs(acts_by_dec.get(d.id, []))
        dec_out.append(o)

    def user(uid):
        return UserRef.model_validate(ctx.db.get(User, uid)) if uid else None

    return MeetingDetail(
        **base.model_dump(),
        attendees=[AttendeeOut.model_validate(a) for a in sorted(attendees, key=lambda a: a.user.display_name)],
        agenda=[AgendaItemOut.model_validate(a) for a in agenda],
        minutes=[MinutesOut.model_validate(m) for m in minutes],
        decisions=dec_out,
        reviewed_by=user(meeting.reviewed_by_id),
        finalized_by=user(meeting.finalized_by_id),
    )


@router.post("/meetings", response_model=MeetingDetail, status_code=status.HTTP_201_CREATED)
def create_meeting(ctx: CtxDep, data: MeetingCreate):
    return _meeting_detail(ctx, committee_service.create_meeting(ctx, data))


@router.get("/meetings/{meeting_id}", response_model=MeetingDetail)
def get_meeting(ctx: CtxDep, meeting_id: uuid.UUID):
    return _meeting_detail(ctx, committee_service.get_meeting(ctx, meeting_id))


@router.patch("/meetings/{meeting_id}", response_model=MeetingDetail)
def update_meeting(ctx: CtxDep, meeting_id: uuid.UUID, data: MeetingUpdate):
    return _meeting_detail(ctx, committee_service.update_meeting(ctx, meeting_id, data))


@router.post("/meetings/{meeting_id}/agenda", response_model=MeetingDetail)
def set_agenda(ctx: CtxDep, meeting_id: uuid.UUID, data: AgendaUpdateIn):
    return _meeting_detail(ctx, committee_service.set_agenda(ctx, meeting_id, data))


@router.post("/meetings/{meeting_id}/minutes", response_model=MeetingDetail)
def save_minutes(ctx: CtxDep, meeting_id: uuid.UUID, data: MinutesIn):
    """Create/update draft minutes; on finalized minutes this records an amendment (reason required)."""
    return _meeting_detail(ctx, committee_service.save_minutes(ctx, meeting_id, data))


@router.post("/meetings/{meeting_id}/decisions", response_model=MeetingDetail, status_code=status.HTTP_201_CREATED)
def record_decision(ctx: CtxDep, meeting_id: uuid.UUID, data: MeetingDecisionIn):
    committee_service.record_decision(ctx, meeting_id, data)
    return _meeting_detail(ctx, committee_service.get_meeting(ctx, meeting_id))


@router.post("/meetings/{meeting_id}/transitions", response_model=MeetingDetail)
def transition_meeting(ctx: CtxDep, meeting_id: uuid.UUID, data: MeetingTransition):
    """Transitions: mark_held, cancel, review (approve true/false), finalize."""
    return _meeting_detail(ctx, committee_service.transition_meeting(ctx, meeting_id, data))
