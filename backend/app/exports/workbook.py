"""Management workbook (.xlsx) generated with openpyxl.

* Same authorization scope and filters as the dashboard; KPI values come from services.metrics so
  the workbook reconciles with the dashboard and the database.
* Every figure is written as a value computed on the server. Formulas appear only as checks on the
  Case Summary and Quality Checks sheets, beside the value they check.
* Each register is an Excel table with its own filter buttons and a unique name (ActionsTable and so on).
* Text cells are forced to the string type and given Excel's quote prefix, so values beginning with
  =, +, -, @ or control characters are displayed as literal text, never evaluated. Numeric fields stay numeric.
* A selection with more than EXPORT_ROW_LIMIT rows in one sheet is refused, never
  shortened. No macros, external links or hidden sheets.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import and_, or_, select

from app.core import clock
from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.exports.common import AUTHOR, SIMULATION_LABEL
from app.models import (
    Action,
    ActionSubmission,
    ChangeRequest,
    Document,
    DocumentRevision,
    Improvement,
    Meeting,
    MeetingAttendee,
    MeetingDecision,
    Obligation,
    ObligationOccurrence,
    Program,
    ReviewRequest,
    RevisionFeedback,
)
from app.models.enums import ACTION_TERMINAL, AttendeeStatus, RevisionStatus
from app.services import access, cases, metrics
from app.services import actions as action_service
from app.services.context import Ctx

HEADER_FILL = PatternFill("solid", fgColor="1E293B")
HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", bold=True, size=14, color="0F172A")
NOTE_FONT = Font(name="Calibri", italic=True, color="475569")
SECTION_FONT = Font(name="Calibri", bold=True, size=12, color="0F172A")
INPUT_FILL = PatternFill("solid", fgColor="FEF3C7")
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n")
NOTICE = (
    f"{SIMULATION_LABEL} FICTIONAL DEMO DATA. SafetyPulse is a demonstration application. Figures are "
    "illustrative, describe internal workflow status only, and are not a legal compliance assessment. "
    "Real decisions require review by qualified personnel."
)


FLAG_LABELS = {
    "overdue": "Overdue",
    "returned": "Returned",
    "missing_documentation": "Missing documentation",
    "reopened": "Reopened",
}


def safe_text(value: str) -> str:
    return ILLEGAL_CHARACTERS_RE.sub("", value)


def is_formula_like(value: str) -> bool:
    return value.startswith(FORMULA_TRIGGERS)


@dataclass
class Column:
    header: str
    get: Callable[[Any], Any]
    kind: str = "text"  # text | int | number | date | datetime | percent
    width: int | None = None


class SheetWriter:
    def __init__(self, ws: Worksheet, tz: str, limit: int):
        self.ws = ws
        self.tz = ZoneInfo(tz)
        self.limit = limit

    def put(self, row: int, col: int, value: Any, kind: str = "text") -> None:
        cell = self.ws.cell(row=row, column=col)
        if value is None:
            cell.value = None
            return
        if kind == "date" and isinstance(value, date):
            cell.value = value
            cell.number_format = "yyyy-mm-dd"
            cell.alignment = Alignment(horizontal="left", vertical="top")
        elif kind == "datetime" and isinstance(value, datetime):
            cell.value = value.astimezone(self.tz).replace(tzinfo=None)
            cell.number_format = "yyyy-mm-dd hh:mm"
            cell.alignment = Alignment(horizontal="left", vertical="top")
        elif (
            kind in ("int", "number", "percent")
            and isinstance(value, (int, float, Decimal))
            and not isinstance(value, bool)
        ):
            cell.value = float(value) if isinstance(value, Decimal) else value
            cell.number_format = {"int": "0", "number": "0.0###", "percent": "0.0"}[kind]
            cell.alignment = Alignment(horizontal="right", vertical="top", indent=1)
        else:
            text = safe_text(value.value if hasattr(value, "value") and not isinstance(value, str) else str(value))
            cell.value = text
            cell.data_type = "s"  # never a formula, even if it starts with "="
            if is_formula_like(text):
                cell.quotePrefix = True  # type: ignore[attr-defined]
            cell.alignment = Alignment(wrap_text=len(text) > 80, vertical="top")

    def formula(self, row: int, col: int, expression: str, number_format: str = "0") -> None:
        cell = self.ws.cell(row=row, column=col, value=expression)
        cell.number_format = number_format

    def heading(self, row: int, text: str) -> None:
        self.ws.cell(row=row, column=1, value=text).font = SECTION_FONT

    def add_table(self, name: str, top: int, columns: int, last_row: int) -> None:
        """Format a range as an Excel table. It keeps one blank row when empty, because a table needs a row."""
        ref = f"A{top}:{get_column_letter(columns)}{max(last_row, top + 1)}"
        t = Table(displayName=name, ref=ref)
        t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
        self.ws.add_table(t)

    def headers(self, row: int, names: Sequence[str]) -> None:
        for i, name in enumerate(names, start=1):
            c = self.ws.cell(row=row, column=i, value=name)
            c.font = HEADER_FONT
            c.fill = HEADER_FILL
            c.alignment = Alignment(vertical="center", wrap_text=True)

    def table(self, columns: Sequence[Column], rows: Iterable[Any], empty_note: str) -> int:
        self.headers(1, [c.header for c in columns])
        self.ws.row_dimensions[1].height = 32
        count = 0
        for row in rows:
            if count >= self.limit:
                raise ValidationFailed(
                    f"The {self.ws.title} sheet would have more than {self.limit:,} rows. "
                    "Choose a program, department or shorter period and export again.",
                    code="export_too_large",
                )
            count += 1
            for i, col in enumerate(columns, start=1):
                self.put(count + 1, i, col.get(row), col.kind)
        self.ws.freeze_panes = "A2"
        self.add_table(f"{self.ws.title.replace(' ', '')}Table", 1, len(columns), count + 1)
        if not count:
            self.ws.cell(row=3, column=1, value=empty_note).font = NOTE_FONT
        for i, col in enumerate(columns, start=1):
            longest = max(
                (len(str(self.ws.cell(row=r, column=i).value or "")) for r in range(2, min(count, 200) + 2)), default=0
            )
            natural = {"date": 12, "datetime": 17}.get(col.kind, min(longest + 2, 60))
            width = col.width or max(natural, len(col.header) / 2 + 5, 11)
            self.ws.column_dimensions[get_column_letter(i)].width = width
            if col.kind == "text":
                for r in range(2, count + 2):
                    cell = self.ws.cell(row=r, column=i)
                    if len(str(cell.value or "")) > width - 1:
                        cell.alignment = Alignment(wrap_text=True, vertical="top")
        return count


def _rev_attr(revs: dict[Any, dict[str, DocumentRevision]], doc: Any, slot: str, attr: str) -> Any:
    rev = revs.get(doc.id, {}).get(slot)
    return getattr(rev, attr) if rev is not None else None


def _name(u: Any) -> str | None:
    return u.display_name if u is not None else None


def left_out(ctx: Ctx, f: metrics.Filters) -> str:
    """Say plainly which records the reader is not seeing."""
    from app.models import Department

    everything = ctx.db.scalars(select(Department.id).where(Department.workspace_id == ctx.ws_id)).all()
    outside = len(set(everything) - set(ctx.scope))
    parts = []
    if outside:
        parts.append(f"Records in {outside} department(s) this persona cannot open are not included.")
    if f.department_id or f.program_id or f.owner_id:
        parts.append("Records that do not match the filters above are not included.")
    parts.append("Obligations, reviews and meetings outside the reporting period are not included.")
    return " ".join(parts)


def build_workbook(ctx: Ctx, filters: metrics.Filters) -> tuple[bytes, dict[str, int], metrics.Dashboard]:
    settings = get_settings()
    dash = metrics.compute(ctx, filters)
    f = dash.filters
    assert f.period_from and f.period_to
    q = metrics.MetricQueries(ctx, f)
    db = ctx.db
    today = dash.today
    lo, hi = clock.local_day_bounds_utc(f.period_from, f.period_to, ctx.tz)
    limit = settings.export_row_limit
    wb = Workbook()
    counts: dict[str, int] = {}

    # ---- data sheets --------------------------------------------------------------------------------------
    def sheet(title: str) -> SheetWriter:
        return SheetWriter(wb.create_sheet(title), ctx.tz, limit)

    programs = db.scalars(select(Program).where(*q.programs()).order_by(Program.code).limit(limit + 1)).all()
    counts["Programs"] = sheet("Programs").table(
        [
            Column("Code", lambda p: p.code, width=10),
            Column("Name", lambda p: p.name, width=40),
            Column("Category", lambda p: p.category.value),
            Column("Department", lambda p: p.department.name),
            Column("Owner", lambda p: _name(p.owner)),
            Column("Sponsor", lambda p: _name(p.sponsor)),
            Column("Status", lambda p: p.status.value),
            Column("Start date", lambda p: p.start_date, "date"),
            Column("Review frequency (months)", lambda p: p.review_frequency_months, "int"),
            Column("Next review date", lambda p: p.next_review_date, "date"),
            Column(
                "Review overdue",
                lambda p: (
                    "Yes"
                    if p.next_review_date
                    and p.next_review_date < today
                    and p.status.value in ("active", "under_review")
                    else "No"
                ),
            ),
            Column("Objectives", lambda p: len(p.objectives), "int"),
        ],
        programs,
        "No programs match the selected filters.",
    )

    occ_stmt = (
        select(ObligationOccurrence)
        .join(Obligation, Obligation.id == ObligationOccurrence.obligation_id)
        .where(
            *q.occurrences(),
            ObligationOccurrence.due_date >= f.period_from,
            ObligationOccurrence.due_date <= f.period_to,
        )
        .order_by(ObligationOccurrence.due_date, ObligationOccurrence.code)
        .limit(limit + 1)
    )
    occs = db.scalars(occ_stmt).all()
    from app.models import EvidenceSubmission

    latest_ev: dict[Any, Any] = {}
    if occs:
        for ev in db.scalars(
            select(EvidenceSubmission)
            .where(EvidenceSubmission.occurrence_id.in_([o.id for o in occs]))
            .order_by(EvidenceSubmission.submitted_at)
        ):
            latest_ev[ev.occurrence_id] = ev

    def on_time(o: ObligationOccurrence) -> str:
        if o.status.value != "accepted" or o.accepted_at is None:
            return ""
        return "Yes" if clock.local_date_of(o.accepted_at, ctx.tz) <= o.due_date else "No"

    counts["Obligations"] = sheet("Obligations").table(
        [
            Column("Occurrence", lambda o: o.code, width=22),
            Column("Obligation", lambda o: o.obligation.code, width=10),
            Column("Title", lambda o: o.obligation.title, width=44),
            Column("Program", lambda o: o.obligation.program.code),
            Column("Department", lambda o: o.obligation.department.name),
            Column("Source type", lambda o: o.obligation.source_type.value),
            Column("Recurrence", lambda o: o.obligation.recurrence.value),
            Column("Owner", lambda o: _name(o.obligation.owner)),
            Column("Evidence reviewer", lambda o: _name(o.reviewer)),
            Column("Due date", lambda o: o.due_date, "date"),
            Column("Status", lambda o: o.status.value),
            Column(
                "Overdue",
                lambda o: (
                    "Yes" if o.status.value not in ("accepted", "waived", "canceled") and o.due_date < today else "No"
                ),
            ),
            Column("Accepted at", lambda o: o.accepted_at, "datetime"),
            Column("Accepted on time", on_time),
            Column(
                "Latest evidence reference",
                lambda o: latest_ev[o.id].reference if o.id in latest_ev else None,
                width=34,
            ),
            Column("Latest evidence decision", lambda o: latest_ev[o.id].decision.value if o.id in latest_ev else None),
            Column("Waive/cancel reason", lambda o: o.closed_reason, width=40),
        ],
        occs,
        "No obligation occurrences are due in the selected period.",
    )

    docs = db.scalars(select(Document).where(*q.documents()).order_by(Document.code).limit(limit + 1)).all()
    revs: dict[Any, dict[str, DocumentRevision]] = {}
    if docs:
        for r in db.scalars(select(DocumentRevision).where(DocumentRevision.document_id.in_([d.id for d in docs]))):
            slot = (
                "effective"
                if r.status == RevisionStatus.EFFECTIVE
                else ("open" if r.status.value in ("draft", "in_review", "changes_requested", "approved") else None)
            )
            if slot:
                revs.setdefault(r.document_id, {})[slot] = r
    counts["Documents"] = sheet("Documents").table(
        [
            Column("Code", lambda d: d.code, width=10),
            Column("Title", lambda d: d.title, width=40),
            Column("Type", lambda d: d.doc_type.value),
            Column("Department", lambda d: d.department.name),
            Column("Owner", lambda d: _name(d.owner)),
            Column("Status", lambda d: d.status.value),
            Column("Effective version", lambda d: _rev_attr(revs, d, "effective", "version_label")),
            Column("Effective date", lambda d: _rev_attr(revs, d, "effective", "effective_date"), "date"),
            Column("Open revision", lambda d: _rev_attr(revs, d, "open", "version_label")),
            Column("Open revision status", lambda d: _rev_attr(revs, d, "open", "status")),
            Column("Next review date", lambda d: d.next_review_date, "date"),
            Column(
                "Review due within horizon",
                lambda d: (
                    "Yes"
                    if d.status.value == "effective"
                    and d.next_review_date
                    and d.next_review_date <= today + timedelta(days=settings.document_review_horizon_days)
                    else "No"
                ),
            ),
        ],
        docs,
        "No documents match the selected filters.",
    )

    # Comments are limited to revisions this persona may open, inside the documents exported above.
    readable = db.scalars(
        select(DocumentRevision.id).where(
            DocumentRevision.document_id.in_([d.id for d in docs]), access.scoped(ctx, DocumentRevision)
        )
    ).all()
    comments = db.execute(
        select(RevisionFeedback, DocumentRevision, Document)
        .join(DocumentRevision, DocumentRevision.id == RevisionFeedback.revision_id)
        .join(Document, Document.id == RevisionFeedback.document_id)
        .where(RevisionFeedback.revision_id.in_(readable))
        .order_by(Document.code, DocumentRevision.revision_number, RevisionFeedback.created_at)
        .limit(limit + 1)
    ).all()
    labels: dict[Any, str] = {}
    if comments:
        labels = {
            r.id: r.version_label
            for r in db.scalars(
                select(DocumentRevision).where(DocumentRevision.document_id.in_({d.id for _, _, d in comments}))
            )
        }

    rr = db.scalars(
        select(ReviewRequest)
        .where(*q.reviews(), ReviewRequest.due_date >= f.period_from, ReviewRequest.due_date <= f.period_to)
        .order_by(ReviewRequest.due_date, ReviewRequest.code)
        .limit(limit + 1)
    ).all()

    def req_counts(r: ReviewRequest) -> tuple[int, int]:
        req = [a for a in r.assignments if a.kind.value in ("required", "final_approver")]
        decided = {d.assignment_id for d in r.decisions}
        return len(req), sum(1 for a in req if a.id in decided)

    counts["Reviews"] = sheet("Reviews").table(
        [
            Column("Code", lambda r: r.code, width=10),
            Column("Title", lambda r: r.title, width=50),
            Column("Target type", lambda r: r.target_type.value),
            Column("Round", lambda r: r.round_number, "int"),
            Column("Requester", lambda r: _name(r.requester)),
            Column("Author", lambda r: _name(r.author)),
            Column("Due date", lambda r: r.due_date, "date"),
            Column("Status", lambda r: r.status.value),
            Column("Required decisions", lambda r: req_counts(r)[0], "int"),
            Column("Decisions recorded", lambda r: req_counts(r)[1], "int"),
            Column("Completed at", lambda r: r.completed_at, "datetime"),
        ],
        rr,
        "No review rounds are due in the selected period.",
    )

    meetings = db.scalars(
        select(Meeting)
        .where(*q.meetings(), Meeting.scheduled_start >= lo, Meeting.scheduled_start < hi)
        .order_by(Meeting.scheduled_start)
        .limit(limit + 1)
    ).all()
    att: dict[Any, dict[str, int]] = {}
    if meetings:
        for a in db.scalars(select(MeetingAttendee).where(MeetingAttendee.meeting_id.in_([m.id for m in meetings]))):
            att.setdefault(a.meeting_id, {s.value: 0 for s in AttendeeStatus})[a.status.value] += 1
    decided: dict[Any, list[str]] = {}
    if meetings:
        for meeting_id, code in db.execute(
            select(MeetingDecision.meeting_id, MeetingDecision.code)
            .where(MeetingDecision.meeting_id.in_([m.id for m in meetings]))
            .order_by(MeetingDecision.code)
        ):
            decided.setdefault(meeting_id, []).append(code)
    counts["Meetings"] = sheet("Meetings").table(
        [
            Column("Code", lambda m: m.code, width=10),
            Column("Committee", lambda m: m.committee.name, width=34),
            Column("Title", lambda m: m.title, width=44),
            Column("Scheduled start", lambda m: m.scheduled_start, "datetime"),
            Column("Status", lambda m: m.status.value),
            Column("Present (marked)", lambda m: att.get(m.id, {}).get("present", 0), "int"),
            Column("Absent (marked)", lambda m: att.get(m.id, {}).get("absent", 0), "int"),
            Column("Apologies (marked)", lambda m: att.get(m.id, {}).get("apologies", 0), "int"),
            Column("Finalized at", lambda m: m.finalized_at, "datetime"),
            Column("Decision references", lambda m: ", ".join(decided.get(m.id, [])), width=24),
        ],
        meetings,
        "No committee meetings are scheduled in the selected period.",
    )

    acts = db.scalars(
        select(Action)
        .where(
            *q.actions(),
            or_(and_(Action.created_at >= lo, Action.created_at < hi), Action.status.not_in(list(ACTION_TERMINAL))),
        )
        .order_by(Action.code)
        .limit(limit + 1)
    ).all()
    sources = action_service.resolve_sources(ctx, list(acts))
    decisions = {
        d.id: (d, code)
        for d, code in db.execute(
            select(MeetingDecision, Meeting.code)
            .join(Meeting, Meeting.id == MeetingDecision.meeting_id)
            .where(
                MeetingDecision.id.in_([a.meeting_decision_id for a in acts if a.meeting_decision_id]),
                access.scoped(ctx, Meeting),
            )
        )
    }

    def decision_ref(a: Action) -> str | None:
        found = decisions.get(a.meeting_decision_id) if a.meeting_decision_id else None
        return f"{found[0].code} ({found[1]})" if found else None

    def flag_text(a: Action) -> str:
        return "; ".join(FLAG_LABELS[x] for x in cases.action_flags(a, today) if x in FLAG_LABELS)

    counts["Actions"] = sheet("Actions").table(
        [
            Column("Code", lambda a: a.code, width=10),
            Column("Title", lambda a: a.title, width=44),
            Column("Origin type", lambda a: a.source_type.value),
            Column("Origin reference", lambda a: sources[a.id].code),
            Column("Program", lambda a: a.program.code if a.program else None),
            Column("Department", lambda a: a.department.name),
            Column("Assignee", lambda a: _name(a.assignee)),
            Column("Priority", lambda a: a.priority.value),
            Column("Due date", lambda a: a.due_date, "date"),
            Column("Status", lambda a: a.status.value),
            Column("Overdue", lambda a: "Yes" if a.status not in ACTION_TERMINAL and a.due_date < today else "No"),
            Column("Created", lambda a: a.created_at, "datetime"),
            Column("Created in period", lambda a: "Yes" if lo <= a.created_at < hi else "No"),
            Column("Verified at", lambda a: a.verified_at, "datetime"),
            Column("Verified by", lambda a: _name(a.verified_by)),
            Column("External reference (fictional)", lambda a: a.external_reference),
            Column("Meeting decision", decision_ref, width=20),
            Column("Evidence status", cases.evidence_state, width=30),
            Column("Evidence reference", lambda a: a.submissions[-1].evidence_reference if a.submissions else None),
            Column("Submissions", lambda a: len(a.submissions), "int"),
            Column("Times reopened", lambda a: a.reopened_count, "int"),
            Column("Exception flags", flag_text, width=30),
        ],
        acts,
        "No actions were created in the period and none are open.",
    )

    # Every attempt for the actions in scope, so the completeness figures can be recounted for any period.
    attempts = db.execute(
        select(ActionSubmission, Action)
        .join(Action, Action.id == ActionSubmission.action_id)
        .where(*q.actions())
        .order_by(Action.code, ActionSubmission.attempt)
        .limit(limit + 1)
    ).all()

    changes = db.scalars(select(ChangeRequest).where(*q.changes()).order_by(ChangeRequest.code).limit(limit + 1)).all()
    related = {
        action_id: code
        for action_id, code in db.execute(
            select(Action.id, Action.code).where(
                Action.id.in_([c.related_action_id for c in changes if c.related_action_id]), access.scoped(ctx, Action)
            )
        )
    }
    counts["Changes"] = sheet("Changes").table(
        [
            Column("Code", lambda c: c.code, width=10),
            Column("Title", lambda c: c.title, width=44),
            Column("Department", lambda c: c.department.name),
            Column("Proposer", lambda c: _name(c.proposer)),
            Column("Owner", lambda c: _name(c.owner)),
            Column("Status", lambda c: c.status.value),
            Column("Target date", lambda c: c.target_date, "date"),
            Column("Approved at", lambda c: c.approved_at, "datetime"),
            Column("Effectiveness due", lambda c: c.effectiveness_due_date, "date"),
            Column(
                "Effectiveness outcome", lambda c: c.effectiveness_outcome.value if c.effectiveness_outcome else None
            ),
            Column("Closed at", lambda c: c.closed_at, "datetime"),
            Column("Affected teams", lambda c: ", ".join(c.affected_teams or []), width=40),
            Column("Follow-up start", lambda c: c.follow_up_start, "date"),
            Column("Follow-up end", lambda c: c.follow_up_end, "date"),
            Column("Related action", lambda c: related.get(c.related_action_id) if c.related_action_id else None),
        ],
        changes,
        "No change requests match the selected filters.",
    )

    imps = db.scalars(select(Improvement).where(*q.improvements()).order_by(Improvement.code).limit(limit + 1)).all()

    def latest(i: Improvement) -> Any:
        return max(i.measurements, key=lambda m: m.period_end) if i.measurements else None

    counts["Improvements"] = sheet("Improvements").table(
        [
            Column("Code", lambda i: i.code, width=10),
            Column("Title", lambda i: i.title, width=40),
            Column("Status", lambda i: i.status.value),
            Column("Owner", lambda i: _name(i.owner)),
            Column("Metric", lambda i: i.metric_name, width=30),
            Column("Unit", lambda i: i.unit),
            Column("Baseline value", lambda i: i.baseline_value, "number"),
            Column("Baseline period start", lambda i: i.baseline_period_start, "date"),
            Column("Baseline period end", lambda i: i.baseline_period_end, "date"),
            Column("Target value", lambda i: i.target_value, "number"),
            Column("Latest result", lambda i: latest(i).value if latest(i) else None, "number"),
            Column("Latest result period end", lambda i: latest(i).period_end if latest(i) else None, "date"),
            Column("External reference (fictional)", lambda i: i.external_reference),
            Column("Baseline numerator", lambda i: i.baseline_numerator, "int"),
            Column("Baseline denominator", lambda i: i.baseline_denominator, "int"),
            Column("Latest numerator", lambda i: latest(i).numerator if latest(i) else None, "int"),
            Column("Latest denominator", lambda i: latest(i).denominator if latest(i) else None, "int"),
            Column("Effectiveness review date", lambda i: i.target_review_date, "date"),
        ],
        imps,
        "No improvement initiatives match the selected filters.",
    )
    counts["Submissions"] = sheet("Submissions").table(
        [
            Column("Action", lambda x: x[1].code, width=10),
            Column("Attempt", lambda x: x[0].attempt, "int"),
            Column("Program", lambda x: x[1].program.code if x[1].program else None),
            Column("Action status", lambda x: x[1].status.value),
            Column("Submitted by", lambda x: _name(x[0].submitted_by)),
            Column("Submitted at", lambda x: x[0].submitted_at, "datetime"),
            Column("Evidence reference", lambda x: (x[0].evidence_reference or "").strip() or None, width=40),
            Column("Decision", lambda x: x[0].decision.value if x[0].decision else "pending"),
            Column("Reviewer", lambda x: _name(x[0].reviewer)),
            Column("Reviewed at", lambda x: x[0].reviewed_at, "datetime"),
            Column("Return reason", lambda x: x[0].decision_reason, width=50),
        ],
        attempts,
        "No completion submissions match the selected filters.",
    )
    counts["Feedback"] = sheet("Feedback").table(
        [
            Column("Document", lambda x: x[2].code, width=11),
            Column("Revision", lambda x: x[1].version_label, width=10),
            Column("Reviewer role", lambda x: x[0].reviewer_role, width=26),
            Column("Comment (simulated)", lambda x: x[0].comment, width=50),
            Column("Response", lambda x: x[0].response, width=50),
            Column("Disposition", lambda x: x[0].disposition.value.replace("_", " ")),
            Column("Resulting section", lambda x: x[0].resulting_section, width=24),
            Column("Resolved in revision", lambda x: labels.get(x[0].resolved_revision_id)),
            Column("Commented at", lambda x: x[0].created_at, "datetime"),
        ],
        comments,
        "No reviewer comments on the documents exported.",
    )

    # ---- overview (first sheet) -------------------------------------------------------------------------
    ov = wb.active
    assert ov is not None
    ov.title = "Overview"
    w = SheetWriter(ov, ctx.tz, limit)
    ov["A1"] = "SafetyPulse management workbook"
    ov["A1"].font = TITLE_FONT
    w.put(2, 1, NOTICE)
    ov["A2"].font = NOTE_FONT
    ov.merge_cells("A2:F2")
    ov["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ov.row_dimensions[2].height = 45
    from app.models import Department, User
    from app.models import Program as P

    def label(model: Any, oid: Any, attr: str) -> str:
        if oid is None:
            return "All in your scope"
        obj = db.get(model, oid)
        return getattr(obj, attr) if obj is not None else str(oid)

    meta = [
        ("Organization", ctx.workspace.name),
        ("Generated at", dash.as_of),
        ("Generated by (persona)", f"{ctx.user.display_name} ({ctx.role.value})"),
        ("Timezone", ctx.tz),
        ("Reporting period start (inclusive)", f.period_from),
        ("Reporting period end (inclusive)", f.period_to),
        ("Department filter", label(Department, f.department_id, "name")),
        ("Program filter", label(P, f.program_id, "name")),
        ("Owner filter", label(User, f.owner_id, "display_name")),
        ("Status cards", "As of the generation time (current backlog), not historical snapshots."),
        ("Records left out", left_out(ctx, f)),
    ]
    row = 4
    for k, v in meta:
        w.put(row, 1, k)
        ov.cell(row=row, column=1).font = Font(name="Calibri", bold=True)
        if isinstance(v, datetime):
            w.put(row, 2, v, "datetime")
        elif isinstance(v, date):
            w.put(row, 2, v, "date")
        else:
            w.put(row, 2, v)
        row += 1
    row += 1
    headers = ["KPI", "Value", "Numerator", "Denominator", "Semantics", "Definition"]
    for i, h in enumerate(headers, start=1):
        c = ov.cell(row=row, column=i, value=h)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
    kpi_header_row = row
    for m in dash.metrics:
        row += 1
        w.put(row, 1, m.label)
        if m.value is None:
            w.put(row, 2, "N/A")
        else:
            whole = float(m.value).is_integer() and not m.display.endswith("%")
            w.put(row, 2, m.value, "percent" if m.display.endswith("%") else "int" if whole else "number")
        w.put(row, 3, m.numerator, "int")
        w.put(row, 4, m.denominator, "int")
        w.put(row, 5, "As of now" if m.semantics == "as_of_now" else "Reporting period")
        w.put(row, 6, m.definition + (f" {m.note}" if m.note else ""))
        for i in range(1, 7):
            side = "right" if 2 <= i <= 4 else "left"
            ov.cell(row=row, column=i).alignment = Alignment(
                horizontal=side, wrap_text=i == 6, vertical="top", indent=int(2 <= i <= 5)
            )
    w.add_table("KpiTable", kpi_header_row, len(headers), row)
    row += 2
    w.put(row, 1, "Rows per sheet")
    ov.cell(row=row, column=1).font = Font(name="Calibri", bold=True)
    for name, n in counts.items():
        row += 1
        w.put(row, 1, name)
        w.put(row, 2, n, "int")
    row += 2
    w.put(
        row,
        1,
        "Percent values are shown as numbers out of 100. All figures on this sheet and the registers are values "
        "calculated by the SafetyPulse server. Quality Checks recounts them with formulas.",
    )
    ov.cell(row=row, column=1).font = NOTE_FONT
    ov.cell(row=row, column=1).alignment = Alignment(wrap_text=False)
    ov.column_dimensions["A"].width = 38
    ov.column_dimensions["B"].width = 28
    ov.column_dimensions["C"].width = 14
    ov.column_dimensions["D"].width = 15
    ov.column_dimensions["E"].width = 18
    ov.column_dimensions["F"].width = 90
    ov.freeze_panes = "A4"

    from app.exports.workbook_checks import case_sheet, quality_sheet

    case_sheet(ctx, f, SheetWriter(wb.create_sheet("Case Summary", 1), ctx.tz, limit))
    quality_sheet(
        SheetWriter(wb.create_sheet("Quality Checks"), ctx.tz, limit), dash, counts, acts=list(acts), docs=list(docs),
        occs=list(occs), horizon=settings.document_review_horizon_days,
    )  # fmt: skip
    for ws in wb.worksheets:
        ws.oddFooter.left.text = SIMULATION_LABEL
        ws.oddFooter.right.text = "Page &P of &N"
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 1 if ws.title in ("Overview", "Quality Checks") else 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        if ws.freeze_panes == "A2":
            ws.print_title_rows = "1:1"

    wb.calculation.fullCalcOnLoad = True
    wb.properties.title = "SafetyPulse management workbook (fictional demo data)"
    wb.properties.creator = AUTHOR
    wb.properties.lastModifiedBy = AUTHOR
    buf = io.BytesIO()
    wb.save(buf)
    return _describe_charts(buf.getvalue()), counts, dash


CHART_TEXT = {
    "Documentation completeness": "Bar chart of documentation completeness by period, beside the illustrative target.",
    "Actions with an exception flag": "Bar chart of the number of actions with each exception flag.",
}


def _describe_charts(data: bytes) -> bytes:
    """Add alternative text to the charts. The workbook library has no setting for it."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            body = src.read(item)
            if item.filename.startswith("xl/drawings/drawing"):
                links = src.read(item.filename.replace("drawings/", "drawings/_rels/") + ".rels").decode()
                chart = src.read("xl/" + re.findall(r"charts/chart\d+\.xml", links)[0]).decode()
                text = next(t for title, t in CHART_TEXT.items() if title in chart)
                described = f'\\1 descr="{text} The table on this sheet holds the values."'
                body = re.sub(r'(<(?:\w+:)?cNvPr id="\d+" name="[^"]*")', described, body.decode()).encode()
            dst.writestr(item, body)
    return out.getvalue()


def filename_for(today: date) -> str:
    return f"safetypulse-management-workbook-{today.isoformat()}.xlsx"
