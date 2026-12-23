"""ORM -> response model conversion with server-derived fields (overdue flags, counts, permissions)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import func, select

from app.core.config import get_settings
from app.models import (
    Action,
    ChangeRequest,
    ChangeVersion,
    Committee,
    Document,
    DocumentRevision,
    EvidenceSubmission,
    Improvement,
    Meeting,
    MeetingAttendee,
    MeetingDecision,
    Obligation,
    ObligationOccurrence,
    Program,
    ProgramReview,
    ReviewRequest,
)
from app.models.enums import (
    ACTION_TERMINAL,
    OCCURRENCE_TERMINAL,
    REVISION_OPEN,
    AssignmentKind,
    MeetingStatus,
    RevisionStatus,
)
from app.schemas.common import ProgramRef
from app.schemas.documents import DocumentOut, ReviewOut, RevisionSummary
from app.schemas.programs import (
    EvidenceOut,
    ObligationOut,
    OccurrenceDetail,
    OccurrenceOut,
    ProgramOut,
    ProgramReviewOut,
)
from app.schemas.work import (
    ActionBrief,
    ActionOut,
    ChangeOut,
    CommitteeOut,
    ImprovementOut,
    MeetingOut,
)
from app.services import access
from app.services import actions as action_service
from app.services import committees as committee_service
from app.services import obligations as obligation_service
from app.services.context import Ctx


def programs_out(ctx: Ctx, rows: Sequence[Program]) -> list[ProgramOut]:
    ids = [p.id for p in rows]
    today = ctx.today()
    occ_counts: dict[uuid.UUID, int] = {}
    act_counts: dict[uuid.UUID, int] = {}
    if ids:
        occ_counts = dict(  # type: ignore[arg-type]
            ctx.db.execute(
                select(ObligationOccurrence.program_id, func.count())
                .where(
                    ObligationOccurrence.program_id.in_(ids),
                    ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL)),
                )
                .group_by(ObligationOccurrence.program_id)
            ).all()
        )
        act_counts = {
            pid: n
            for pid, n in ctx.db.execute(
                select(Action.program_id, func.count())
                .where(Action.program_id.in_(ids), Action.status.not_in(list(ACTION_TERMINAL)))
                .group_by(Action.program_id)
            ).all()
            if pid is not None
        }
    out = []
    for p in rows:
        o = ProgramOut.model_validate(p)
        o.review_overdue = bool(
            p.next_review_date and p.next_review_date < today and p.status.value in ("active", "under_review")
        )
        o.open_obligations = int(occ_counts.get(p.id, 0))
        o.open_actions = int(act_counts.get(p.id, 0))
        out.append(o)
    return out


def program_reviews_out(rows: Sequence[ProgramReview]) -> list[ProgramReviewOut]:
    return [ProgramReviewOut.model_validate(r) for r in rows]


def obligations_out(ctx: Ctx, rows: Sequence[Obligation]) -> list[ObligationOut]:
    ids = [o.id for o in rows]
    today = ctx.today()
    stats: dict[uuid.UUID, tuple] = {}
    if ids:
        for oid, open_n, overdue_n, next_due in ctx.db.execute(
            select(
                ObligationOccurrence.obligation_id,
                func.count().filter(ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL))),
                func.count().filter(
                    ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL)), ObligationOccurrence.due_date < today
                ),
                func.min(ObligationOccurrence.due_date).filter(
                    ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL))
                ),
            )
            .where(ObligationOccurrence.obligation_id.in_(ids))
            .group_by(ObligationOccurrence.obligation_id)
        ).all():
            stats[oid] = (open_n, overdue_n, next_due)
    out = []
    for ob in rows:
        o = ObligationOut.model_validate(ob)
        open_n, overdue_n, next_due = stats.get(ob.id, (0, 0, None))
        o.open_occurrences, o.overdue_occurrences, o.next_due_date = int(open_n), int(overdue_n), next_due
        out.append(o)
    return out


def fresh[T](ctx: Ctx, obj: T) -> T:
    """Flush pending writes and reload the row with its eager relationships, so responses written in the
    same request (e.g. verified_by after a verification) never show stale relationship values."""
    ctx.db.flush()
    ctx.db.refresh(obj)
    return obj


def occurrence_out(ctx: Ctx, occ: ObligationOccurrence) -> OccurrenceOut:
    o = OccurrenceOut.model_validate(occ)
    today = ctx.today()
    o.is_overdue = obligation_service.is_overdue(occ, today)
    o.accepted_on_time = obligation_service.accepted_on_time(occ, ctx.tz)
    o.days_until_due = (occ.due_date - today).days
    return o


def occurrence_detail(ctx: Ctx, occ: ObligationOccurrence) -> OccurrenceDetail:
    occ = fresh(ctx, occ)
    base = occurrence_out(ctx, occ)
    evidence = ctx.db.scalars(
        select(EvidenceSubmission)
        .where(EvidenceSubmission.occurrence_id == occ.id)
        .order_by(EvidenceSubmission.submitted_at.desc())
    ).all()
    return OccurrenceDetail(**base.model_dump(), evidence=[EvidenceOut.model_validate(e) for e in evidence])


def documents_out(ctx: Ctx, rows: Sequence[Document]) -> list[DocumentOut]:
    ids = [d.id for d in rows]
    revs: dict[uuid.UUID, dict[str, DocumentRevision]] = {}
    if ids:
        for r in ctx.db.scalars(
            select(DocumentRevision).where(
                DocumentRevision.document_id.in_(ids),
                DocumentRevision.status.in_([RevisionStatus.EFFECTIVE, *REVISION_OPEN]),
            )
        ):
            slot = "effective" if r.status == RevisionStatus.EFFECTIVE else "open"
            revs.setdefault(r.document_id, {})[slot] = r
    horizon = ctx.today() + timedelta(days=get_settings().document_review_horizon_days)
    hide_open = ctx.role.value in ("viewer", "stakeholder_reviewer")
    out = []
    for d in rows:
        o = DocumentOut.model_validate(d)
        eff = revs.get(d.id, {}).get("effective")
        opn = revs.get(d.id, {}).get("open")
        o.effective_revision = RevisionSummary.model_validate(eff) if eff else None
        o.open_revision = RevisionSummary.model_validate(opn) if (opn and not hide_open) else None
        o.review_due_soon = bool(d.next_review_date and d.status.value == "effective" and d.next_review_date <= horizon)
        out.append(o)
    return out


def review_out(ctx: Ctx, r: ReviewRequest) -> ReviewOut:
    o = ReviewOut.model_validate(r)
    o.is_overdue = r.status.value in ("requested", "in_review") and r.due_date < ctx.today()
    mine = next((a for a in r.assignments if a.reviewer_id == ctx.user.id), None)
    if mine:
        o.my_assignment_kind = mine.kind
        d = next((d for d in r.decisions if d.assignment_id == mine.id), None)
        o.my_decision = d.decision if d else None
        if r.status.value in ("requested", "in_review") and d is None and mine.kind != AssignmentKind.CONSULTED:
            if mine.kind == AssignmentKind.FINAL_APPROVER:
                decided = {x.assignment_id for x in r.decisions}
                o.awaiting_me = all(a.id in decided for a in r.assignments if a.kind == AssignmentKind.REQUIRED)
            else:
                o.awaiting_me = True
    return o


def committees_out(ctx: Ctx, rows: Sequence[Committee]) -> list[CommitteeOut]:
    out = []
    now = ctx.now()
    for c in rows:
        o = CommitteeOut.model_validate(c)
        prog_ids = [p.program_id for p in c.program_links]
        if prog_ids:
            o.programs = [
                ProgramRef.model_validate(p) for p in ctx.db.scalars(select(Program).where(Program.id.in_(prog_ids)))
            ]
        o.next_meeting = ctx.db.scalar(
            select(func.min(Meeting.scheduled_start)).where(
                Meeting.committee_id == c.id, Meeting.status == MeetingStatus.PLANNED, Meeting.scheduled_start >= now
            )
        )
        o.meetings_count = int(
            ctx.db.scalar(select(func.count()).select_from(Meeting).where(Meeting.committee_id == c.id)) or 0
        )
        o.open_actions = int(
            ctx.db.scalar(
                select(func.count())
                .select_from(Action)
                .join(MeetingDecision, MeetingDecision.id == Action.meeting_decision_id)
                .join(Meeting, Meeting.id == MeetingDecision.meeting_id)
                .where(Meeting.committee_id == c.id, Action.status.not_in(list(ACTION_TERMINAL)))
            )
            or 0
        )
        out.append(o)
    return out


def meetings_out(ctx: Ctx, rows: Sequence[Meeting]) -> list[MeetingOut]:
    ids = [m.id for m in rows]
    attendees: dict[uuid.UUID, list[MeetingAttendee]] = {}
    open_actions: dict[uuid.UUID, int] = {}
    if ids:
        for a in ctx.db.scalars(select(MeetingAttendee).where(MeetingAttendee.meeting_id.in_(ids))):
            attendees.setdefault(a.meeting_id, []).append(a)
        open_actions = dict(
            ctx.db.execute(
                select(MeetingDecision.meeting_id, func.count())
                .join(Action, Action.meeting_decision_id == MeetingDecision.id)
                .where(MeetingDecision.meeting_id.in_(ids), Action.status.not_in(list(ACTION_TERMINAL)))
                .group_by(MeetingDecision.meeting_id)
            ).all()
        )  # type: ignore[arg-type]
    out = []
    for m in rows:
        o = MeetingOut.model_validate(m)
        o.attendance_counts = committee_service.attendance_counts(attendees.get(m.id, []))
        o.open_actions = int(open_actions.get(m.id, 0))
        out.append(o)
    return out


def actions_out(ctx: Ctx, rows: Sequence[Action]) -> list[ActionOut]:
    sources = action_service.resolve_sources(ctx, list(rows))
    today = ctx.today()
    out = []
    for a in rows:
        o = ActionOut.model_validate(a)
        o.is_overdue = action_service.is_overdue(a, today)
        o.source = sources.get(a.id)
        out.append(o)
    return out


def action_briefs(rows: Sequence[Action]) -> list[ActionBrief]:
    return [ActionBrief.model_validate(a) for a in rows]


def related_action(ctx: Ctx, change: ChangeRequest) -> ActionBrief | None:
    """Related context only. Hidden actions are left out rather than named."""
    if change.related_action_id is None:
        return None
    row = ctx.db.scalar(select(Action).where(Action.id == change.related_action_id, access.scoped(ctx, Action)))
    return ActionBrief.model_validate(row) if row else None


def changes_out(ctx: Ctx, rows: Sequence[ChangeRequest]) -> list[ChangeOut]:
    ids = [c.id for c in rows]
    versions: dict[uuid.UUID, int] = {}
    if ids:
        versions = dict(
            ctx.db.execute(
                select(ChangeVersion.change_id, func.max(ChangeVersion.version_number))
                .where(ChangeVersion.change_id.in_(ids))
                .group_by(ChangeVersion.change_id)
            ).all()
        )  # type: ignore[arg-type]
    out = []
    for c in rows:
        o = ChangeOut.model_validate(c)
        o.current_version_number = int(versions.get(c.id, 0))
        out.append(o)
    return out


def improvements_out(rows: Sequence[Improvement]) -> list[ImprovementOut]:
    out = []
    for i in rows:
        o = ImprovementOut.model_validate(i)
        if i.measurements:
            latest = max(i.measurements, key=lambda m: m.period_end)
            o.latest_value, o.latest_period_end = latest.value, latest.period_end
        out.append(o)
    return out
