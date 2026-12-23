"""Case Summary and Quality Checks sheets of the management workbook.

Server values are written first. The formula beside each one recounts the exported registers, so a reader can
see that they agree and can try another review date without changing the exported figures."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from app.exports.common import SIMULATION_LABEL
from app.exports.workbook import FLAG_LABELS, INPUT_FILL, NOTE_FONT, TITLE_FONT, SheetWriter
from app.models import Action, Document, ObligationOccurrence
from app.models.enums import ACTION_TERMINAL, OCCURRENCE_TERMINAL, ActionStatus, DocumentStatus, OccurrenceStatus
from app.services import cases, metrics
from app.services.context import Ctx

TEAL, SLATE, LIGHT = "0F766E", "475569", "CBD5E1"
OPEN_ACTION = 'ActionsTable[Status],"<>verified",ActionsTable[Status],"<>canceled"'
OPEN_OCCURRENCE = ",".join(f'ObligationsTable[Status],"<>{s.value}"' for s in OCCURRENCE_TERMINAL)


def _has_evidence(a: Action) -> bool:
    return bool(a.submissions and (a.submissions[-1].evidence_reference or "").strip())


def _title(w: SheetWriter, title: str, note: str) -> None:
    w.ws["A1"] = title
    w.ws["A1"].font = TITLE_FONT
    w.ws["A2"] = SIMULATION_LABEL
    w.ws["A2"].font = NOTE_FONT
    w.ws["A3"] = note


def _wrap(w: SheetWriter, first: int, last: int, columns: int) -> None:
    for row in w.ws.iter_rows(min_row=first, max_row=last, max_col=columns):
        for cell in row:
            cell.alignment = Alignment(horizontal="left", wrap_text=True, vertical="top")


def _bar(title: str, y_title: str | None, width: float = 17, height: float = 7.5) -> BarChart:
    chart = BarChart()
    chart.type = "bar"
    chart.style = 10
    chart.title = title
    chart.width, chart.height = width, height
    chart.gapWidth = 60
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.x_axis.scaling.orientation = "maxMin"
    chart.y_axis.majorGridlines = None
    chart.y_axis.title = y_title
    chart.y_axis.number_format = "0"
    return chart


def _finish(chart: BarChart, colors: Sequence[str]) -> None:
    for series, color in zip(chart.series, colors, strict=True):
        series.graphicalProperties = GraphicalProperties(solidFill=color)
        series.graphicalProperties.line.solidFill = color
        series.dLbls = DataLabelList()
        series.dLbls.showVal = True
        for off in ("showSerName", "showCatName", "showLegendKey", "showPercent"):
            setattr(series.dLbls, off, False)


# ---- Case Summary ------------------------------------------------------------------------------------------
def _recount(program: str, start: int | str, end: int | str, *, complete: bool) -> str:
    extra = ',SubmissionsTable[Evidence reference],"<>",SubmissionsTable[Reviewer],"<>"' if complete else ""
    return (
        f'COUNTIFS(SubmissionsTable[Program],{program},SubmissionsTable[Action status],"<>canceled",'
        f'SubmissionsTable[Decision],"<>pending",SubmissionsTable[Reviewed at],">="&{start},'
        f'SubmissionsTable[Reviewed at],"<"&({end}+1){extra})'
    )


def case_sheet(ctx: Ctx, f: metrics.Filters, w: SheetWriter) -> None:
    """Cases inside the exported scope. Each linked record keeps its own access check."""
    loaded = []
    for row in cases.list_cases(ctx):
        case = cases.get_case(ctx, case_id=row.id)
        r = cases.load(ctx, case)
        if f.program_id and r.program.id != f.program_id:
            continue
        if f.department_id and r.program.department_id != f.department_id:
            continue
        loaded.append((r, cases.summary(ctx, case)))
    _title(w, "Case summary", "Decision text and dates come from the saved records at the export time.")
    ws = w.ws
    if not loaded:
        ws["A5"] = "No improvement case matches the selected filters."
        ws["A5"].font = NOTE_FONT
        ws.column_dimensions["A"].width = 60
        return

    top = 5
    w.headers(
        top,
        [
            "Case", "Program", "State", "Affected teams", "Restricted", "Record gap", "Decision", "Recommendation",
            "Outcome",
        ],
    )  # fmt: skip
    n = top
    for r, s in loaded:
        n += 1
        hidden = "Not available to this persona"
        values: list[Any] = [
            s.title, s.program.code, r.case.kind.value, ", ".join(s.affected_teams), s.restricted_records,
            s.gap or hidden, s.decision_needed or hidden, s.recommendation or hidden,
            s.measure.outcome if s.measure else hidden,
        ]  # fmt: skip
        for i, v in enumerate(values, start=1):
            w.put(n, i, v, "int" if i == 5 else "text")
    _wrap(w, top + 1, n, 9)
    w.add_table("CasesTable", top, 9, n)

    top = n + 3
    w.heading(top - 1, "Documentation completeness, percent of reviewed submissions")
    names = [
        "Measure",
        "Program",
        "Period start",
        "Period",
        "Period end",
        "Complete",
        "Reviewed",
        "Rate",
        "Target",
        "Recount",
    ]
    w.headers(top, names)
    n = top
    recount = f.owner_id is None  # an owner filter removes some of the submissions the measure counts
    for r, _ in loaded:
        imp, change = r.improvement, r.change
        if imp is None:
            continue
        last = imp.measurements[-1] if imp.measurements else None
        periods: list[tuple[Any, ...]] = [
            ("Baseline", imp.baseline_period_start, imp.baseline_period_end, imp.baseline_numerator,
             imp.baseline_denominator, imp.baseline_value),
            ("Follow-up", last.period_start, last.period_end, last.numerator, last.denominator, last.value)
            if last
            else ("Follow-up (pending)", change.follow_up_start if change else None,
                  change.follow_up_end if change else None, None, None, None),
        ]  # fmt: skip
        for period, start, end, complete, reviewed, value in periods:
            n += 1
            cells = [
                (f"{imp.code} {period.lower()}", "text"), (r.program.code, "text"), (start, "date"), (period, "text"),
                (end, "date"), (complete, "int"), (reviewed, "int"), (value, "percent"), (imp.target_value, "percent"),
                ("Pending" if value is None else None, "text"),
            ]  # fmt: skip
            for col, (v, kind) in enumerate(cells, start=1):
                w.put(n, col, v, kind)
            if recount and value is not None:
                total = _recount(f"B{n}", f"C{n}", f"E{n}", complete=False)
                part = _recount(f"B{n}", f"C{n}", f"E{n}", complete=True)
                w.formula(n, 10, f'=IF({total}=0,"N/A",ROUND(100*{part}/{total},1))', "0.0")
    if n > top:
        for cells_ in ws.iter_rows(min_row=top + 1, max_row=n, max_col=len(names)):
            for cell in cells_:
                cell.alignment = Alignment(horizontal="left")
        w.add_table("CaseMeasuresTable", top, len(names), n)
        chart = _bar("Documentation completeness (%)", None, 22, 9)
        chart.y_axis.scaling.min, chart.y_axis.scaling.max = 0, 100
        chart.add_data(Reference(ws, min_col=8, max_col=9, min_row=top, max_row=n), titles_from_data=True)
        chart.set_categories(Reference(ws, min_col=1, min_row=top + 1, max_row=n))
        _finish(chart, [TEAL, LIGHT])
        ws.add_chart(chart, f"A{n + 3}")
        w.put(
            n + 1,
            1,
            "A missing follow-up value means the period has not ended. The case records are fictional and do not show "
            "that the procedure caused a change.",
        )
        ws.cell(row=n + 1, column=1).font = NOTE_FONT
        ws.cell(row=n + 1, column=1).alignment = Alignment(wrap_text=False)
        n += 21

    top = n + 3
    w.heading(top - 1, "Stages")
    names = ["Stage", "Record", "Case", "Status", "Date", "Decision", "Evidence", "Review", "Next step", "Blocked by"]
    w.headers(top, names)
    n = top
    for r, s in loaded:
        for st in s.stages:
            n += 1
            row_values: list[Any] = [
                st.title, st.code or "Restricted", r.case.kind.value, st.status or "restricted", st.record_date,
                st.decision, st.evidence, st.review, st.next_step, " ".join(st.blocked),
            ]  # fmt: skip
            for i, v in enumerate(row_values, start=1):
                w.put(n, i, v, "date" if i == 5 else "text")
    _wrap(w, top + 1, n, 10)
    w.add_table("CaseStagesTable", top, len(names), n)
    for letter, width in zip("ABCDEFGHIJ", (27, 12, 13, 24, 12, 38, 34, 38, 38, 34), strict=True):
        ws.column_dimensions[letter].width = width


# ---- Quality Checks ----------------------------------------------------------------------------------------
def quality_sheet(
    w: SheetWriter,
    dash: metrics.Dashboard,
    counts: dict[str, int],
    *,
    acts: list[Action],
    docs: list[Document],
    occs: list[ObligationOccurrence],
    horizon: int,
) -> None:
    ws, today = w.ws, dash.today
    _title(w, "Quality checks", "Each formula recounts the exported sheets. The server value is beside it.")
    w.put(5, 1, "Exported snapshot date")
    w.put(5, 2, today, "date")
    w.put(5, 3, "Fixed. The date these records were exported.")
    w.put(6, 1, "Review date for testing")
    w.put(6, 2, today, "date")
    w.put(6, 3, "Editable. Only the figures under “At another review date” respond to it.")
    w.put(7, 1, "Reporting period start")
    w.put(7, 2, dash.period_from, "date")
    w.put(8, 1, "Reporting period end")
    w.put(8, 2, dash.period_to, "date")
    ws["B6"].fill = INPUT_FILL
    for r in range(5, 9):
        ws.cell(row=r, column=1).font = Font(name="Calibri", bold=True)
    rule = DataValidation(type="date", operator="greaterThan", formula1="36526", showErrorMessage=True)
    rule.error, rule.errorTitle = "Enter a date.", "Review date"
    ws.add_data_validation(rule)
    rule.add("B6")
    assert ws.parent is not None
    for name, cell in (("SnapshotDate", 5), ("ReviewDate", 6), ("PeriodStart", 7), ("PeriodEnd", 8)):
        ws.parent.defined_names[name] = DefinedName(name, attr_text=f"'Quality Checks'!$B${cell}")

    # -- another review date
    open_acts = [a for a in acts if a.status not in ACTION_TERMINAL]
    open_occs = [o for o in occs if o.status not in OCCURRENCE_TERMINAL]
    effective = [d for d in docs if d.status == DocumentStatus.EFFECTIVE and d.next_review_date]
    w.heading(10, "At another review date")
    w.headers(11, ["Figure", "Exported value", "At review date", "Difference", "How it is counted"])
    scenario = [
        (
            "Overdue actions",
            sum(a.due_date < today for a in open_acts),
            f'=COUNTIFS({OPEN_ACTION},ActionsTable[Due date],"<"&ReviewDate)',
            "Actions not verified or canceled, due before the date. An action due on the date is not overdue.",
        ),
        (
            "Overdue obligations due in the period",
            sum(o.due_date < today for o in open_occs),
            f'=COUNTIFS({OPEN_OCCURRENCE},ObligationsTable[Due date],"<"&ReviewDate)',
            "Exported occurrences not accepted, waived or canceled, due before the date.",
        ),
        (
            f"Document reviews due within {horizon} days",
            sum(d.next_review_date <= today + timedelta(days=horizon) for d in effective if d.next_review_date),
            f'=COUNTIFS(DocumentsTable[Status],"effective",DocumentsTable[Next review date],'
            f'"<="&(ReviewDate+{horizon}))',
            "Effective documents, including reviews already past due.",
        ),
    ]
    row = 11
    for label, value, formula, how in scenario:
        row += 1
        w.put(row, 1, label)
        w.put(row, 2, value, "int")
        w.formula(row, 3, formula)
        w.formula(row, 4, f"=C{row}-B{row}", "+0;-0;0")
        w.put(row, 5, how)
    w.add_table("ReviewDateTable", 11, 5, row)

    # -- reconciliation
    m = {x.key: x for x in dash.metrics}
    complete = m[metrics.COMPLETENESS_KEY]
    verified, accepted = m["action_verification_rate"], m["acceptance_rate"]
    in_period = (
        'SubmissionsTable[Action status],"<>canceled",SubmissionsTable[Decision],"<>pending",'
        'SubmissionsTable[Reviewed at],">="&PeriodStart,SubmissionsTable[Reviewed at],"<"&(PeriodEnd+1)'
    )
    created = 'ActionsTable[Created in period],"Yes",ActionsTable[Status],"<>canceled"'
    settled = [OccurrenceStatus.WAIVED, OccurrenceStatus.CANCELED]
    eligible = ",".join(f'ObligationsTable[Status],"<>{s.value}"' for s in settled)
    without = [a for a in acts if a.status == ActionStatus.VERIFIED and not _has_evidence(a)]
    checks: list[tuple[str, Any, str]] = [
        ("Submissions reviewed in the period", complete.denominator, f"=COUNTIFS({in_period})"),
        (
            "Reviewed submissions with complete records",
            complete.numerator,
            f'=COUNTIFS({in_period},SubmissionsTable[Evidence reference],"<>",SubmissionsTable[Reviewer],"<>")',
        ),
        ("Actions created in the period", verified.denominator, f"=COUNTIFS({created})"),
        (
            "Of those, verified",
            verified.numerator,
            '=COUNTIFS(ActionsTable[Created in period],"Yes",ActionsTable[Status],"verified")',
        ),
        ("Obligations due in the period", accepted.denominator,
            f"=COUNTIFS({eligible},ObligationsTable[Occurrence],\"<>\")"),
        ("Of those, accepted", accepted.numerator, '=COUNTIFS(ObligationsTable[Status],"accepted")'),
        ("Overdue actions at the snapshot date", m["actions_overdue"].value,
         f'=COUNTIFS({OPEN_ACTION},ActionsTable[Due date],"<"&SnapshotDate)'),
        ("Verified actions without an evidence reference", len(without),
         '=COUNTIFS(ActionsTable[Status],"verified",ActionsTable[Evidence reference],"")'),
        ("Verified actions checked by their own assignee", 0,
         '=SUMPRODUCT((ActionsTable[Status]="verified")*(ActionsTable[Verified by]=ActionsTable[Assignee]))'),
        ("Repeated action codes", 0,
         '=SUMPRODUCT((ActionsTable[Code]<>"")*(COUNTIF(ActionsTable[Code],ActionsTable[Code])>1))'),
    ]  # fmt: skip
    first = {"Obligations": "Occurrence", "Submissions": "Action", "Feedback": "Document"}
    for name, n in counts.items():
        checks.append((f"Rows on {name}", n, f'=COUNTIF({name}Table[{first.get(name, "Code")}],"<>")'))
    top = row + 3
    w.heading(top - 1, "Server value against a recount")
    w.headers(top, ["Check", "Server value", "Recount", "Result"])
    row = top
    for label, value, formula in checks:
        row += 1
        w.put(row, 1, label)
        w.put(row, 2, value, "int")
        w.formula(row, 3, formula)
        w.formula(row, 4, f'=IF(B{row}=C{row},"Agrees","Differs")', "General")
    w.add_table("ChecksTable", top, 4, row)
    differs = PatternFill("solid", bgColor="FECACA")
    ws.conditional_formatting.add(
        f"D{top + 1}:D{row}", CellIsRule(operator="equal", formula=['"Differs"'], fill=differs)
    )

    # -- exception flags, with a chart linked to the cells
    top = row + 3
    w.heading(top - 1, "Actions with an exception flag")
    w.headers(top, ["Flag", "Exported value", "Recount"])
    row = top
    for key, label in FLAG_LABELS.items():
        row += 1
        w.put(row, 1, label)
        w.put(row, 2, sum(key in cases.action_flags(a, today) for a in acts), "int")
        w.formula(row, 3, f'=COUNTIF(ActionsTable[Exception flags],"*{label}*")')
    w.add_table("FlagsTable", top, 3, row)
    w.put(row + 1, 1, "One action can carry several flags, so the rows do not add up to a number of actions.")
    ws.cell(row=row + 1, column=1).font = NOTE_FONT
    chart = _bar("Actions with an exception flag", None, 15, 7)
    chart.legend = None
    chart.add_data(Reference(ws, min_col=2, min_row=top, max_row=row), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=top + 1, max_row=row))
    _finish(chart, [TEAL])
    ws.add_chart(chart, "E17")
    ws.cell(row=row + 1, column=1).alignment = Alignment(wrap_text=False)
    for cells in ws.iter_rows(min_row=5, max_row=row, min_col=3, max_col=5):
        for cell in cells:
            if isinstance(cell.value, str) and (cell.column == 5 or cell.row < 9):
                cell.alignment = Alignment(horizontal="left", indent=1)
            elif cell.column == 4 and str(cell.value).startswith("=IF"):
                cell.alignment = Alignment(horizontal="right")
    for letter, width in zip("ABCDE", (48, 16, 16, 13, 90), strict=True):
        ws.column_dimensions[letter].width = width
