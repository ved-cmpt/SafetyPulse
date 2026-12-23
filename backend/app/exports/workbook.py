"""Management workbook (.xlsx) generated with openpyxl.

* Same authorization scope and filters as the dashboard; KPI values come from services.metrics so
  the workbook reconciles with the dashboard and the database.
* No formulas are written: every value is computed server-side.
* Text cells are forced to the string type and given Excel's quote prefix, so values beginning with
  =, +, -, @ or control characters are displayed as literal text, never evaluated. Numeric fields stay numeric.
* A selection with more than EXPORT_ROW_LIMIT rows in one sheet is refused, never
  shortened. No macros, external links or hidden sheets.
"""

from __future__ import annotations

import io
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
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import and_, or_, select

from app.core import clock
from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.models import (
    Action,
    ChangeRequest,
    Document,
    DocumentRevision,
    Improvement,
    Meeting,
    MeetingAttendee,
    Obligation,
    ObligationOccurrence,
    Program,
    ReviewRequest,
)
from app.models.enums import ACTION_TERMINAL, AttendeeStatus, RevisionStatus
from app.services import actions as action_service
from app.services import metrics
from app.services.context import Ctx

HEADER_FILL = PatternFill("solid", fgColor="1E293B")
HEADER_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14, color="0F172A")
NOTE_FONT = Font(italic=True, color="475569")
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n")
NOTICE = (
    "FICTIONAL DEMO DATA. SafetyPulse is a demonstration application. Figures are illustrative, describe internal "
    "workflow status only, and are not a legal compliance assessment. Real decisions require review by "
    "qualified personnel."
)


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
        elif kind == "datetime" and isinstance(value, datetime):
            cell.value = value.astimezone(self.tz).replace(tzinfo=None)
            cell.number_format = "yyyy-mm-dd hh:mm"
        elif (
            kind in ("int", "number", "percent")
            and isinstance(value, (int, float, Decimal))
            and not isinstance(value, bool)
        ):
            cell.value = float(value) if isinstance(value, Decimal) else value
            cell.number_format = {"int": "0", "number": "0.0###", "percent": "0.0"}[kind]
        else:
            text = safe_text(value.value if hasattr(value, "value") and not isinstance(value, str) else str(value))
            cell.value = text
            cell.data_type = "s"  # never a formula, even if it starts with "="
            if is_formula_like(text):
                cell.quotePrefix = True  # type: ignore[attr-defined]
            if len(text) > 80:
                cell.alignment = Alignment(wrap_text=True, vertical="top")

    def table(self, columns: Sequence[Column], rows: Iterable[Any], empty_note: str) -> int:
        for i, col in enumerate(columns, start=1):
            c = self.ws.cell(row=1, column=i, value=col.header)
            c.font = HEADER_FONT
            c.fill = HEADER_FILL
            c.alignment = Alignment(vertical="center")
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
        last_col = get_column_letter(len(columns))
        self.ws.freeze_panes = "A2"
        if count:
            self.ws.auto_filter.ref = f"A1:{last_col}{count + 1}"
        else:
            note = self.ws.cell(row=3, column=1, value=empty_note)
            note.font = NOTE_FONT
            self.ws.auto_filter.ref = f"A1:{last_col}1"
        for i, col in enumerate(columns, start=1):
            letter = get_column_letter(i)
            width = col.width or min(
                max(
                    len(col.header) + 2,
                    *(len(str(self.ws.cell(row=r, column=i).value or "")) for r in range(2, min(count, 200) + 2)),
                    12,
                ),
                60,
            )
            self.ws.column_dimensions[letter].width = width
        return count


def _rev_attr(revs: dict[Any, dict[str, DocumentRevision]], doc: Any, slot: str, attr: str) -> Any:
    rev = revs.get(doc.id, {}).get(slot)
    return getattr(rev, attr) if rev is not None else None


def _name(u: Any) -> str | None:
    return u.display_name if u is not None else None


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
        ],
        acts,
        "No actions were created in the period and none are open.",
    )

    changes = db.scalars(select(ChangeRequest).where(*q.changes()).order_by(ChangeRequest.code).limit(limit + 1)).all()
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
        ],
        imps,
        "No improvement initiatives match the selected filters.",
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
    ]
    row = 4
    for k, v in meta:
        w.put(row, 1, k)
        ov.cell(row=row, column=1).font = Font(bold=True)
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
            w.put(row, 2, m.value, "percent" if m.display.endswith("%") else "number")
        w.put(row, 3, m.numerator, "int")
        w.put(row, 4, m.denominator, "int")
        w.put(row, 5, "As of now" if m.semantics == "as_of_now" else "Reporting period")
        w.put(row, 6, m.definition + (f" {m.note}" if m.note else ""))
        ov.cell(row=row, column=6).alignment = Alignment(wrap_text=True, vertical="top")
    ov.auto_filter.ref = f"A{kpi_header_row}:F{row}"
    row += 2
    w.put(row, 1, "Rows per sheet")
    ov.cell(row=row, column=1).font = Font(bold=True)
    for name, n in counts.items():
        row += 1
        w.put(row, 1, name)
        w.put(row, 2, n, "int")
    row += 2
    w.put(
        row,
        1,
        "Percent values are shown as numbers out of 100. Values are calculated by the SafetyPulse server; "
        "the workbook contains no formulas.",
    )
    ov.cell(row=row, column=1).font = NOTE_FONT
    ov.column_dimensions["A"].width = 38
    ov.column_dimensions["B"].width = 28
    ov.column_dimensions["C"].width = 12
    ov.column_dimensions["D"].width = 13
    ov.column_dimensions["E"].width = 18
    ov.column_dimensions["F"].width = 90
    ov.freeze_panes = "A4"

    wb.properties.title = "SafetyPulse management workbook (fictional demo data)"
    wb.properties.creator = "SafetyPulse demo"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), counts, dash


def filename_for(today: date) -> str:
    return f"safetypulse-management-workbook-{today.isoformat()}.xlsx"
