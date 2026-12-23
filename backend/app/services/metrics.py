"""Management metrics. One implementation feeds the dashboard, reports and the Excel workbook.

Date semantics
* Business dates (due dates, review dates) are date-only values in the workspace timezone.
* Period filters use an inclusive start date and an exclusive next-day end
  (instants converted with the workspace timezone; storage is UTC).
* "As of now" cards are current backlog/status counts, not historical snapshots.
* Period metrics use occurrence/event dates (due date, created_at, verified_at) inside the period.
* A rate whose denominator is zero is reported as N/A, never 0% or 100%.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import and_, case, exists, func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.models import (
    Action,
    ActionSubmission,
    ChangeAffectedProgram,
    ChangeRequest,
    ChangeVersion,
    Committee,
    Document,
    DocumentRevision,
    Improvement,
    Meeting,
    ObligationOccurrence,
    Program,
    ReviewAssignment,
    ReviewDecision,
    ReviewRequest,
)
from app.models.enums import (
    ACTION_TERMINAL,
    OCCURRENCE_TERMINAL,
    ActionStatus,
    AssignmentKind,
    ChangeStatus,
    DocumentStatus,
    ImprovementStatus,
    MeetingStatus,
    OccurrenceStatus,
    ProgramStatus,
    ReviewStatus,
    RevisionStatus,
)
from app.services.context import Ctx

UPCOMING_DAYS = 14
COMPLETENESS_KEY = "documentation_completeness"
COMPLETENESS_DEFINITION = (
    "Reviewed completion submissions that hold an evidence reference, a reviewer and a review date / all completion "
    "submissions reviewed in the period. Each reviewed attempt counts once, including returned ones. Pending "
    "submissions and canceled actions are excluded. A complete record is not the same as an approved one."
)


@dataclass
class Filters:
    department_id: uuid.UUID | None = None
    program_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    period_from: date | None = None
    period_to: date | None = None

    def resolved(self, today: date) -> Filters:
        to = self.period_to or today
        frm = self.period_from or (to - timedelta(days=89))
        return Filters(self.department_id, self.program_id, self.owner_id, frm, to)

    def query(self) -> dict[str, str]:
        out: dict[str, str] = {}
        if self.department_id:
            out["department_id"] = str(self.department_id)
        if self.program_id:
            out["program_id"] = str(self.program_id)
        if self.owner_id:
            out["owner_id"] = str(self.owner_id)
        return out


@dataclass
class Metric:
    key: str
    label: str
    value: float | int | None
    display: str
    definition: str
    semantics: str  # "as_of_now" | "period"
    numerator: int | None = None
    denominator: int | None = None
    link: str | None = None
    note: str | None = None


@dataclass
class Dashboard:
    as_of: datetime
    today: date
    timezone: str
    period_from: date
    period_to: date
    filters: Filters
    metrics: list[Metric]
    charts: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    lists: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


def _rate(num: int, den: int) -> tuple[float | None, str]:
    if den == 0:
        return None, "N/A"
    value = round(100.0 * num / den, 1)
    return value, f"{value:.1f}%"


@dataclass
class Completeness:
    numerator: int
    denominator: int
    value: float | None
    display: str
    period_from: date
    period_to: date
    source: str


def reviewed_submissions(ctx: Ctx, f: Filters) -> list[Any]:
    """Predicates for completion submissions reviewed inside the period, dated by the review decision."""
    f = f.resolved(ctx.today())
    assert f.period_from and f.period_to
    lo, hi = clock.local_day_bounds_utc(f.period_from, f.period_to, ctx.tz)
    return [
        *MetricQueries(ctx, f).actions(),
        Action.id == ActionSubmission.action_id,
        Action.status != ActionStatus.CANCELED,
        ActionSubmission.decision.is_not(None),
        ActionSubmission.reviewed_at >= lo,
        ActionSubmission.reviewed_at < hi,
    ]


def submission_is_complete() -> Any:
    return and_(
        func.coalesce(func.trim(ActionSubmission.evidence_reference), "") != "",
        ActionSubmission.reviewer_id.is_not(None),
        ActionSubmission.reviewed_at.is_not(None),
    )


def documentation_completeness(ctx: Ctx, filters: Filters) -> Completeness:
    f = filters.resolved(ctx.today())
    assert f.period_from and f.period_to
    num, den = ctx.db.execute(
        select(
            func.count(ActionSubmission.id.distinct()).filter(submission_is_complete()),
            func.count(ActionSubmission.id.distinct()),
        ).where(*reviewed_submissions(ctx, f))
    ).one()
    value, display = _rate(num, den)
    return Completeness(
        num,
        den,
        value,
        display,
        f.period_from,
        f.period_to,
        f"Action completion submissions reviewed {clock.long_date(f.period_from)} to {clock.long_date(f.period_to)}",
    )


def _link(path: str, f: Filters, **extra: Any) -> str:
    params = {**f.query(), **{k: str(v) for k, v in extra.items() if v is not None}}
    return f"{path}?{urlencode(params)}" if params else path


class MetricQueries:
    """Scope- and filter-aware base predicates per entity."""

    def __init__(self, ctx: Ctx, f: Filters):
        self.ctx = ctx
        self.f = f
        self.ws = ctx.ws_id
        self.scope = list(ctx.scope) or [uuid.UUID(int=0)]

    def _base(self, model: Any, dept_col: Any, program_col: Any | None, owner_col: Any | None) -> list[Any]:
        preds = [model.workspace_id == self.ws, dept_col.in_(self.scope)]
        if self.f.department_id:
            preds.append(dept_col == self.f.department_id)
        if self.f.program_id is not None and program_col is not None:
            preds.append(program_col == self.f.program_id)
        if self.f.owner_id is not None and owner_col is not None:
            preds.append(owner_col == self.f.owner_id)
        return preds

    def programs(self) -> list[Any]:
        return self._base(Program, Program.department_id, Program.id, Program.owner_id)

    def occurrences(self) -> list[Any]:
        from app.models import Obligation

        preds = self._base(
            ObligationOccurrence, ObligationOccurrence.department_id, ObligationOccurrence.program_id, None
        )
        if self.f.owner_id:
            preds.append(
                exists().where(
                    Obligation.id == ObligationOccurrence.obligation_id, Obligation.owner_id == self.f.owner_id
                )
            )
        return preds

    def documents(self) -> list[Any]:
        return self._base(Document, Document.department_id, Document.program_id, Document.owner_id)

    def actions(self) -> list[Any]:
        return self._base(Action, Action.department_id, Action.program_id, Action.assignee_id)

    def changes(self) -> list[Any]:
        preds = self._base(ChangeRequest, ChangeRequest.department_id, None, ChangeRequest.owner_id)
        if self.f.program_id:
            preds.append(
                exists().where(
                    ChangeVersion.change_id == ChangeRequest.id,
                    ChangeAffectedProgram.change_version_id == ChangeVersion.id,
                    ChangeAffectedProgram.program_id == self.f.program_id,
                )
            )
        return preds

    def improvements(self) -> list[Any]:
        return self._base(Improvement, Improvement.department_id, Improvement.program_id, Improvement.owner_id)

    def reviews(self) -> list[Any]:
        preds = self._base(ReviewRequest, ReviewRequest.department_id, None, ReviewRequest.author_id)
        if self.f.program_id:
            preds.append(
                exists().where(
                    DocumentRevision.id == ReviewRequest.document_revision_id,
                    Document.id == DocumentRevision.document_id,
                    Document.program_id == self.f.program_id,
                )
            )
        return preds

    def meetings(self) -> list[Any]:
        preds = [Meeting.workspace_id == self.ws, Meeting.department_id.in_(self.scope)]
        if self.f.department_id:
            preds.append(Meeting.department_id == self.f.department_id)
        if self.f.program_id:
            from app.models import CommitteeProgram

            preds.append(
                exists().where(
                    CommitteeProgram.committee_id == Meeting.committee_id,
                    CommitteeProgram.program_id == self.f.program_id,
                )
            )
        return preds


def _count(db: Session, model: Any, *preds: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*preds)) or 0)


def compute(ctx: Ctx, filters: Filters) -> Dashboard:
    db = ctx.db
    today = ctx.today()
    tz = ctx.tz
    f = filters.resolved(today)
    assert f.period_from and f.period_to
    lo, hi = clock.local_day_bounds_utc(f.period_from, f.period_to, tz)
    q = MetricQueries(ctx, f)
    settings = get_settings()
    metrics: list[Metric] = []

    # --- programs --------------------------------------------------------------------------
    active_programs = _count(
        db, Program, *q.programs(), Program.status.in_([ProgramStatus.ACTIVE, ProgramStatus.UNDER_REVIEW])
    )
    metrics.append(
        Metric(
            "active_programs",
            "Active programs",
            active_programs,
            str(active_programs),
            "Programs with status active or under review (not draft or archived).",
            "as_of_now",
            link=_link("/app/programs", f, status="active"),
        )
    )
    review_horizon = today + timedelta(days=30)
    programs_review_due = _count(
        db,
        Program,
        *q.programs(),
        Program.status.in_([ProgramStatus.ACTIVE, ProgramStatus.UNDER_REVIEW]),
        Program.next_review_date <= review_horizon,
    )
    metrics.append(
        Metric(
            "program_reviews_due",
            "Program reviews due (30 days)",
            programs_review_due,
            str(programs_review_due),
            "Active/under-review programs whose next review date is within 30 days or already past.",
            "as_of_now",
            link=_link("/app/programs", f, review_due="30"),
        )
    )

    # --- obligations ---------------------------------------------------------------------------
    nonterminal = ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL))
    outstanding = _count(db, ObligationOccurrence, *q.occurrences(), nonterminal)
    overdue = _count(db, ObligationOccurrence, *q.occurrences(), nonterminal, ObligationOccurrence.due_date < today)
    metrics.append(
        Metric(
            "outstanding_obligations",
            "Outstanding obligations",
            outstanding,
            str(outstanding),
            "Obligation occurrences not yet accepted, waived or canceled (all generated due dates).",
            "as_of_now",
            link=_link("/app/obligations", f, view="occurrences", status="outstanding"),
        )
    )
    metrics.append(
        Metric(
            "overdue_obligations",
            "Overdue obligations",
            overdue,
            str(overdue),
            f"Outstanding occurrences with a due date before today ({today.isoformat()}, {tz}).",
            "as_of_now",
            link=_link("/app/obligations", f, view="occurrences", status="overdue"),
        )
    )
    due_in_period = and_(
        ObligationOccurrence.due_date >= f.period_from,
        ObligationOccurrence.due_date <= f.period_to,
        ObligationOccurrence.status.not_in([OccurrenceStatus.WAIVED, OccurrenceStatus.CANCELED]),
    )
    eligible = _count(db, ObligationOccurrence, *q.occurrences(), due_in_period)
    accepted = _count(
        db,
        ObligationOccurrence,
        *q.occurrences(),
        due_in_period,
        ObligationOccurrence.status == OccurrenceStatus.ACCEPTED,
    )
    occ_rows = db.execute(
        select(ObligationOccurrence.due_date, ObligationOccurrence.accepted_at).where(
            *q.occurrences(), due_in_period, ObligationOccurrence.status == OccurrenceStatus.ACCEPTED
        )
    ).all()
    on_time = sum(1 for due, acc in occ_rows if acc is not None and clock.local_date_of(acc, tz) <= due)
    val, disp = _rate(accepted, eligible)
    metrics.append(
        Metric(
            "acceptance_rate",
            "Evidence acceptance rate",
            val,
            disp,
            "Accepted occurrences / occurrences due in the period, excluding waived and canceled. "
            "Measures internal evidence review only; it is not a legal compliance rating.",
            "period",
            accepted,
            eligible,
            link=_link("/app/obligations", f, view="occurrences", due_from=f.period_from, due_to=f.period_to),
            note=f"{eligible - accepted} due-in-period occurrence(s) still pending or returned.",
        )
    )
    val, disp = _rate(on_time, eligible)
    metrics.append(
        Metric(
            "on_time_acceptance",
            "On-time acceptance",
            val,
            disp,
            "Occurrences accepted on or before their due date (local date of acceptance) / the same "
            "eligible due-in-period denominator.",
            "period",
            on_time,
            eligible,
            link=_link("/app/obligations", f, view="occurrences", due_from=f.period_from, due_to=f.period_to),
        )
    )

    # --- documents and reviews -----------------------------------------------------------------
    doc_horizon = today + timedelta(days=settings.document_review_horizon_days)
    docs_review_due = _count(
        db,
        Document,
        *q.documents(),
        Document.status == DocumentStatus.EFFECTIVE,
        Document.next_review_date <= doc_horizon,
    )
    metrics.append(
        Metric(
            "document_reviews_due",
            f"Document reviews due ({settings.document_review_horizon_days} days)",
            docs_review_due,
            str(docs_review_due),
            f"Effective documents whose next review date is on or before {doc_horizon.isoformat()} "
            "(includes reviews already past due).",
            "as_of_now",
            link=_link("/app/documents", f, review_due=str(settings.document_review_horizon_days)),
        )
    )
    rev_doc = and_(DocumentRevision.document_id == Document.id)
    pending_revisions = int(
        db.scalar(
            select(func.count())
            .select_from(DocumentRevision)
            .join(Document, rev_doc)
            .where(*q.documents(), DocumentRevision.status == RevisionStatus.IN_REVIEW)
        )
        or 0
    )
    awaiting_publication = int(
        db.scalar(
            select(func.count())
            .select_from(DocumentRevision)
            .join(Document, rev_doc)
            .where(*q.documents(), DocumentRevision.status == RevisionStatus.APPROVED)
        )
        or 0
    )
    metrics.append(
        Metric(
            "revisions_pending_approval",
            "Revisions pending approval",
            pending_revisions,
            str(pending_revisions),
            "Document revisions currently in stakeholder review.",
            "as_of_now",
            link=_link("/app/documents", f, revision_status="in_review"),
            note=f"{awaiting_publication} approved revision(s) awaiting publication.",
        )
    )
    req_assign = (
        select(func.count())
        .select_from(ReviewAssignment)
        .join(ReviewRequest, ReviewRequest.id == ReviewAssignment.review_id)
        .where(
            *q.reviews(),
            ReviewAssignment.kind.in_([AssignmentKind.REQUIRED, AssignmentKind.FINAL_APPROVER]),
            ReviewRequest.status != ReviewStatus.CANCELED,
            ReviewRequest.due_date >= f.period_from,
            ReviewRequest.due_date <= f.period_to,
        )
    )
    reviews_due = int(db.scalar(req_assign) or 0)
    reviews_done = int(
        db.scalar(req_assign.where(exists().where(ReviewDecision.assignment_id == ReviewAssignment.id))) or 0
    )
    val, disp = _rate(reviews_done, reviews_due)
    metrics.append(
        Metric(
            "review_completion_rate",
            "Review completion rate",
            val,
            disp,
            "Required reviewer and final-approver decisions recorded / all required assignments on review "
            "rounds due in the period. Canceled rounds are excluded.",
            "period",
            reviews_done,
            reviews_due,
            link=_link("/app/reviews", f, due_from=f.period_from, due_to=f.period_to),
        )
    )

    # --- actions -----------------------------------------------------------------------------
    action_open = Action.status.not_in(list(ACTION_TERMINAL))
    actions_overdue = _count(db, Action, *q.actions(), action_open, Action.due_date < today)
    actions_due = _count(
        db,
        Action,
        *q.actions(),
        action_open,
        Action.due_date >= today,
        Action.due_date <= today + timedelta(days=UPCOMING_DAYS),
    )
    metrics.append(
        Metric(
            "actions_due",
            f"Actions due ({UPCOMING_DAYS} days)",
            actions_due,
            str(actions_due),
            f"Open actions due between today and {UPCOMING_DAYS} days from today.",
            "as_of_now",
            link=_link("/app/actions", f, due="upcoming"),
        )
    )
    metrics.append(
        Metric(
            "actions_overdue",
            "Overdue actions",
            actions_overdue,
            str(actions_overdue),
            "Actions not verified or canceled whose due date is before today.",
            "as_of_now",
            link=_link("/app/actions", f, status="overdue"),
        )
    )
    created_in_period = and_(Action.created_at >= lo, Action.created_at < hi, Action.status != ActionStatus.CANCELED)
    created = _count(db, Action, *q.actions(), created_in_period)
    verified = _count(db, Action, *q.actions(), created_in_period, Action.status == ActionStatus.VERIFIED)
    val, disp = _rate(verified, created)
    metrics.append(
        Metric(
            "action_verification_rate",
            "Action verification rate",
            val,
            disp,
            "Verified actions / non-canceled actions created in the period.",
            "period",
            verified,
            created,
            link=_link("/app/actions", f, created_from=f.period_from, created_to=f.period_to),
        )
    )
    completeness = documentation_completeness(ctx, f)
    metrics.append(
        Metric(
            COMPLETENESS_KEY,
            "Documentation completeness",
            completeness.value,
            completeness.display,
            COMPLETENESS_DEFINITION,
            "period",
            completeness.numerator,
            completeness.denominator,
            link=_link("/app/queue", f, flag="missing_documentation"),
            note=completeness.source,
        )
    )
    turnaround = db.execute(
        select(func.avg(func.extract("epoch", Action.verified_at - Action.created_at)), func.count()).where(
            *q.actions(), Action.status == ActionStatus.VERIFIED, Action.verified_at >= lo, Action.verified_at < hi
        )
    ).one()
    avg_days = round(float(turnaround[0]) / 86400, 1) if turnaround[0] is not None else None
    metrics.append(
        Metric(
            "avg_action_turnaround_days",
            "Avg. closed action turnaround",
            avg_days,
            "N/A" if avg_days is None else f"{avg_days:.1f} days",
            "Mean of (verified_at - created_at) for actions verified in the period; unresolved actions are excluded.",
            "period",
            int(turnaround[1] or 0),
            int(turnaround[1] or 0),
        )
    )

    # --- change management -------------------------------------------------------------------
    eff_due = and_(
        ChangeRequest.effectiveness_due_date >= f.period_from,
        ChangeRequest.effectiveness_due_date <= f.period_to,
        ChangeRequest.status != ChangeStatus.WITHDRAWN,
    )
    eff_eligible = _count(db, ChangeRequest, *q.changes(), eff_due)
    eff_done = _count(db, ChangeRequest, *q.changes(), eff_due, ChangeRequest.effectiveness_reviewed_at.is_not(None))
    val, disp = _rate(eff_done, eff_eligible)
    metrics.append(
        Metric(
            "change_effectiveness_completed",
            "Change effectiveness reviews completed",
            val,
            disp,
            "Changes with an effectiveness review recorded / changes whose effectiveness review was due "
            "in the period (withdrawn excluded).",
            "period",
            eff_done,
            eff_eligible,
            link=_link("/app/changes", f, status="effectiveness_review"),
        )
    )
    open_changes = _count(
        db,
        ChangeRequest,
        *q.changes(),
        ChangeRequest.status.not_in([ChangeStatus.CLOSED, ChangeStatus.WITHDRAWN, ChangeStatus.REJECTED]),
    )
    metrics.append(
        Metric(
            "open_changes",
            "Changes in pipeline",
            open_changes,
            str(open_changes),
            "Change requests not closed, rejected or withdrawn.",
            "as_of_now",
            link=_link("/app/changes", f),
        )
    )

    # --- improvements & committees -------------------------------------------------------------
    active_impr = _count(
        db,
        Improvement,
        *q.improvements(),
        Improvement.status.in_(
            [
                ImprovementStatus.APPROVED,
                ImprovementStatus.IMPLEMENTING,
                ImprovementStatus.EFFECTIVENESS_REVIEW,
                ImprovementStatus.REVISE,
            ]
        ),
    )
    metrics.append(
        Metric(
            "active_improvements",
            "Active improvement initiatives",
            active_impr,
            str(active_impr),
            "Initiatives approved, implementing, in effectiveness review or under revision.",
            "as_of_now",
            link=_link("/app/improvements", f),
        )
    )
    followups = int(
        db.scalar(
            select(func.count())
            .select_from(Action)
            .where(*q.actions(), Action.meeting_decision_id.is_not(None), action_open)
        )
        or 0
    )
    followups_overdue = int(
        db.scalar(
            select(func.count())
            .select_from(Action)
            .where(*q.actions(), Action.meeting_decision_id.is_not(None), action_open, Action.due_date < today)
        )
        or 0
    )
    minutes_pending = _count(
        db,
        Meeting,
        *q.meetings(),
        Meeting.status.in_([MeetingStatus.HELD, MeetingStatus.MINUTES_DRAFT, MeetingStatus.REVIEWED]),
    )
    metrics.append(
        Metric(
            "committee_followups",
            "Committee follow-up actions",
            followups,
            str(followups),
            "Open actions raised from committee meeting decisions.",
            "as_of_now",
            link=_link("/app/actions", f, source_type="meeting_decision", status="open_all"),
            note=f"{followups_overdue} overdue; {minutes_pending} meeting(s) with minutes not finalized.",
        )
    )

    dash = Dashboard(
        as_of=ctx.now(),
        today=today,
        timezone=tz,
        period_from=f.period_from,
        period_to=f.period_to,
        filters=f,
        metrics=metrics,
    )

    # --- charts (each has a text/table alternative in the UI) -----------------------------------
    occ_status = db.execute(
        select(ObligationOccurrence.status, func.count()).where(*q.occurrences()).group_by(ObligationOccurrence.status)
    ).all()
    occ_counts = {s.value: 0 for s in OccurrenceStatus}
    occ_counts.update({s.value: int(c) for s, c in occ_status})
    occ_counts["overdue"] = overdue
    dash.charts["obligation_status"] = [{"status": k, "count": v} for k, v in occ_counts.items()]
    act_status = db.execute(select(Action.status, func.count()).where(*q.actions()).group_by(Action.status)).all()
    act_counts = {s.value: 0 for s in ActionStatus}
    act_counts.update({s.value: int(c) for s, c in act_status})
    dash.charts["action_status"] = [{"status": k, "count": v} for k, v in act_counts.items()]
    chg = db.execute(
        select(ChangeRequest.status, func.count()).where(*q.changes()).group_by(ChangeRequest.status)
    ).all()
    chg_counts = {s.value: 0 for s in ChangeStatus}
    chg_counts.update({s.value: int(c) for s, c in chg})
    dash.charts["change_pipeline"] = [{"status": k, "count": v} for k, v in chg_counts.items()]
    imp = db.execute(
        select(Improvement.status, func.count()).where(*q.improvements()).group_by(Improvement.status)
    ).all()
    imp_counts = {s.value: 0 for s in ImprovementStatus}
    imp_counts.update({s.value: int(c) for s, c in imp})
    dash.charts["improvement_status"] = [{"status": k, "count": v} for k, v in imp_counts.items()]
    dash.charts["obligation_trend"] = _monthly_trend(ctx, q, today)

    # --- lists -------------------------------------------------------------------------------
    upcoming = (
        db.execute(
            select(ObligationOccurrence)
            .where(
                *q.occurrences(), nonterminal, ObligationOccurrence.due_date <= today + timedelta(days=UPCOMING_DAYS)
            )
            .order_by(ObligationOccurrence.due_date)
            .limit(8)
        )
        .scalars()
        .all()
    )
    dash.lists["obligations_attention"] = [
        {
            "id": str(o.id),
            "code": o.code,
            "title": o.obligation.title,
            "due_date": o.due_date.isoformat(),
            "status": o.status.value,
            "overdue": o.due_date < today,
            "link": f"/app/occurrences/{o.id}",
        }
        for o in upcoming
    ]
    acts = (
        db.execute(
            select(Action)
            .where(*q.actions(), action_open, Action.due_date <= today + timedelta(days=UPCOMING_DAYS))
            .order_by(Action.due_date)
            .limit(8)
        )
        .scalars()
        .all()
    )
    dash.lists["actions_attention"] = [
        {
            "id": str(a.id),
            "code": a.code,
            "title": a.title,
            "due_date": a.due_date.isoformat(),
            "status": a.status.value,
            "overdue": a.due_date < today,
            "assignee": a.assignee.display_name,
            "link": f"/app/actions/{a.id}",
        }
        for a in acts
    ]
    meetings = (
        db.execute(
            select(Meeting)
            .where(*q.meetings(), Meeting.status == MeetingStatus.PLANNED, Meeting.scheduled_start >= ctx.now())
            .order_by(Meeting.scheduled_start)
            .limit(5)
        )
        .scalars()
        .all()
    )
    dash.lists["upcoming_meetings"] = [
        {
            "id": str(m.id),
            "code": m.code,
            "title": m.title,
            "scheduled_start": m.scheduled_start.isoformat(),
            "committee": m.committee.name,
            "link": f"/app/meetings/{m.id}",
        }
        for m in meetings
    ]
    return dash


def _monthly_trend(ctx: Ctx, q: MetricQueries, today: date) -> list[dict[str, Any]]:
    """Last six due-months: eligible (non-waived/canceled), accepted, accepted on time."""
    first = date(today.year, today.month, 1)
    start = clock.add_months_clamped(first, -5)
    rows = ctx.db.execute(
        select(ObligationOccurrence.due_date, ObligationOccurrence.status, ObligationOccurrence.accepted_at).where(
            *q.occurrences(),
            ObligationOccurrence.due_date >= start,
            ObligationOccurrence.due_date <= today,
            ObligationOccurrence.status.not_in([OccurrenceStatus.WAIVED, OccurrenceStatus.CANCELED]),
        )
    ).all()
    buckets: dict[str, dict[str, Any]] = {}
    for i in range(6):
        m = clock.add_months_clamped(start, i)
        key = m.strftime("%Y-%m")
        buckets[key] = {"month": key, "due": 0, "accepted": 0, "on_time": 0}
    for due, status, acc in rows:
        b = buckets.get(due.strftime("%Y-%m"))
        if b is None:
            continue
        b["due"] += 1
        if status == OccurrenceStatus.ACCEPTED:
            b["accepted"] += 1
            if acc is not None and clock.local_date_of(acc, ctx.tz) <= due:
                b["on_time"] += 1
    return list(buckets.values())


def committee_counts(ctx: Ctx) -> int:
    return _count(ctx.db, Committee, Committee.workspace_id == ctx.ws_id)


def status_case(column: Any, mapping: dict[Any, str]) -> Any:
    return case(mapping, value=column)
