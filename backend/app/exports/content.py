"""Turns saved records into document content. Every linked record is checked for this persona before it is used.

Nothing here invents a figure or a result: a missing value is written as "Not recorded" or "Pending"."""

from __future__ import annotations

import difflib
import itertools
import re
import uuid
from typing import Any

from sqlalchemy import select

from app.core.errors import NotFound
from app.exports.model import (
    Bars,
    Block,
    Bullets,
    DeckModel,
    DocumentModel,
    Grid,
    Heading,
    PageBreak,
    Para,
    Slide,
    clip,
    from_markdown,
    sections,
)
from app.models import (
    Action,
    AgendaItem,
    ChangeRequest,
    ChangeVersion,
    Document,
    DocumentRevision,
    ImprovementCase,
    Meeting,
    MeetingAttendee,
    MeetingDecision,
    MinutesRevision,
    ReviewRequest,
    User,
)
from app.models.enums import ActionStatus, ChangeStatus, MinutesStatus, ReviewStatus, RevisionStatus
from app.services import access, cases, feedback
from app.services import changes as change_service
from app.services.cases import CaseRecords, fmt, words
from app.services.context import Ctx

NOT_RECORDED = "Not recorded"
STEP = re.compile(r"(?:^|\s)(?=\d+\.\s)")


def person(u: User | None) -> str:
    return f"{u.display_name}, {u.job_title}" if u else NOT_RECORDED


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def rate(value: Any) -> str:
    return f"{value.normalize():f}%"


def _decided(change: ChangeRequest) -> bool:
    return change.approved_at is not None


def _change_status(change: ChangeRequest, version: ChangeVersion) -> str:
    state = words(change.status)
    draft = "" if _decided(change) else "Draft for committee review. "
    return f"{draft}Proposal version {version.version_number}, {state}"


# ---- program improvement proposal ----------------------------------------------------------------------------
def _revisions(r: CaseRecords) -> tuple[DocumentRevision | None, DocumentRevision | None]:
    """The published revision being replaced, and the one that replaces it."""
    target = r.proposed or r.effective
    if target is None:
        return None, None
    older = [
        x
        for x in r.revisions
        if x.revision_number < target.revision_number
        and x.status in (RevisionStatus.EFFECTIVE, RevisionStatus.SUPERSEDED)
    ]
    return (older[-1] if older else None), target


def _revision_state(rev: DocumentRevision) -> str:
    if rev.status == RevisionStatus.EFFECTIVE:
        return "in force"
    if rev.status == RevisionStatus.SUPERSEDED:
        return "superseded"
    return f"draft, {words(rev.status)}"


def _side_by_side(base: DocumentRevision, target: DocumentRevision) -> Grid:
    old, new = sections(base.body_markdown), sections(target.body_markdown)
    names = list(new) + [k for k in old if k not in new]
    rows = [
        [name, old.get(name, "Not in this revision"), new.get(name, "Removed")]
        for name in names
        if old.get(name) != new.get(name)
    ]
    return Grid(
        rows or [["All sections", "No difference in wording", "No difference in wording"]],
        ["Section", f"Revision {base.version_label} ({_revision_state(base)})",
         f"Revision {target.version_label} ({_revision_state(target)})"],
        (1.1, 2.3, 3.1),
        "Current and proposed procedure wording by section",
    )  # fmt: skip


def _feedback_grid(ctx: Ctx, r: CaseRecords) -> Grid | None:
    if r.document is None:
        return None
    labels = {x.id: x.version_label for x in r.revisions}
    rows = []
    for f in feedback.list_feedback(ctx, r.document.id):
        result = cap(words(f.disposition))
        if f.resulting_section:
            result += f". Section {f.resulting_section}"
        if f.resolved_revision_id in labels:
            result += f", revision {labels[f.resolved_revision_id]}"
        rows.append([labels.get(f.revision_id, ""), f.reviewer_role, f.comment, f.response or "No answer yet", result])
    if not rows:
        return None
    return Grid(
        rows,
        ["Rev.", "Reviewer", "Comment", "Answer", "Result"],
        (0.5, 1.15, 2.1, 2.1, 1.35),
        "Simulated reviewer comments, answers and the section that changed",
    )


def _review_rows(ctx: Ctx, reviews: list[tuple[str, ReviewRequest | None]]) -> list[list[str]]:
    rows = []
    for target, review in reviews:
        if review is None:
            continue
        done = {d.assignment_id: d for d in review.decisions}
        for a in review.assignments:
            d = done.get(a.id)
            verdict = "Waiting" if d is None else ("Approved" if d.decision.value == "approve" else "Changes requested")
            if d is None and review.status == ReviewStatus.CANCELED:
                verdict = "Round canceled"
            rows.append([target, person(a.reviewer), verdict, fmt(d.decided_at, ctx.tz) if d else ""])
    return rows


def _rollout(ctx: Ctx, r: CaseRecords, version: ChangeVersion) -> list[Block]:
    if r.change_actions:
        return [
            Grid(
                [
                    [a.code, a.title, person(a.assignee), fmt(a.due_date, ctx.tz), a.completion_criteria,
                     cap(words(a.status))]
                    for a in r.change_actions
                ],
                ["Action", "Task", "Owner", "Due", "Acceptance criteria", "Status now"],
                (0.75, 1.6, 1.35, 0.85, 1.6, 0.85),
                "Rollout actions with owner, due date and acceptance criteria",
            )
        ]  # fmt: skip
    steps = [re.sub(r"^\d+\.\s*", "", s).strip() for s in STEP.split(version.implementation_plan) if s.strip()]
    return [
        Bullets(steps, numbered=True) if steps else Para("No rollout plan has been written."),
        Para("Actions with owners and due dates are assigned when the change is approved."),
    ]


def _measure_grid(s: Any) -> Grid:
    m = s.measure
    result = (
        f"{m.result_display}: {m.result_numerator} of {m.result_denominator} reviewed submissions"
        if m.result_display
        else "Pending. The follow-up period has not ended, so there is no result."
    )
    return Grid(
        [
            ["Measure", f"{m.name} ({m.code})"],
            ["Definition", m.definition],
            ["Baseline",
             f"{m.baseline_display}: {m.baseline_numerator} of {m.baseline_denominator} reviewed submissions, "
             f"{m.baseline_period}"],
            ["Illustrative target", m.target_display],
            ["Follow-up period", m.follow_up_period],
            ["Result", result],
            ["Limits", m.limits],
        ],
        widths=(1.3, 5.4),
        summary="Measurement plan with baseline, target and result",
    )  # fmt: skip


RECORD_CHECKS = [
    "Finding and area are described so that someone else can locate the item",
    "Date found is recorded",
    "One person is named to act, with a due date",
    "What was done is described",
    "Evidence reference opens and matches the finding",
    "Verifier did not do the work",
    "Decision and decision date are recorded",
    "A returned record has a reason, a named owner and a new date",
]


def _checklist() -> Grid:
    return Grid(
        [[c, "", "", ""] for c in RECORD_CHECKS],
        ["Check", "Yes", "No", "Note"],
        (3.6, 0.5, 0.5, 2.1),
        "Blank inspection record checklist",
        tall=True,
    )


def _incident_form() -> Grid:
    fields = [
        "Report type (near miss, incident, observation)", "Date and time", "Area", "Reported by (role)",
        "What happened, facts only", "What was done at the time", "Evidence reference", "Owner of the follow-up",
        "Follow-up due date", "Verifier (did not do the work)", "Decision and date",
    ]  # fmt: skip
    return Grid([[f, ""] for f in fields], widths=(2.4, 4.3), summary="Blank incident or near-miss form", tall=True)


def _example(ctx: Ctx, r: CaseRecords) -> list[Block]:
    ref = r.reference
    if ref is None:
        return []
    a = r.action
    last = a.submissions[-1] if a and a.submissions else None
    rows = [
        ["Report type", "Observation"],
        ["Record", f"{ref.code}, external reference"],
        ["Date found", fmt(ref.observed_on, ctx.tz)],
        ["Area", ref.area],
        ["Finding", ref.original_note],
        ["Status in the source", f"“{ref.original_status}”"],
        ["Missing from the source", cap(", ".join(ref.missing_fields)) or "Nothing"],
    ]
    if a:
        rows += [
            ["Follow-up", f"{a.code}: {a.title}"],
            ["Owner and due date", f"{person(a.assignee)}, {fmt(a.due_date, ctx.tz)}"],
            ["Evidence reference", (last.evidence_reference if last else None) or NOT_RECORDED],
            [
                "Verifier and decision",
                f"{person(last.reviewer)}: {words(last.decision)}, {fmt(last.reviewed_at, ctx.tz)}"
                if last and last.decision
                else NOT_RECORDED,
            ],
        ]
    return [
        Heading("Completed example (fictional observation)", 2),
        Grid(rows, widths=(1.7, 5.0), summary=f"Completed example for {ref.code}"),
    ]


def proposal(ctx: Ctx, program_id: uuid.UUID) -> DocumentModel:
    """Program improvement proposal for one case."""
    case = cases.get_case(ctx, program_id=program_id)
    r = cases.load(ctx, case)
    change, version = r.change, r.change_version
    if change is None or version is None:
        raise NotFound("Case not found")
    s = cases.summary(ctx, case)
    done = _decided(change)
    base, target = _revisions(r)
    blocks: list[Block] = [
        Grid(
            [
                ["Program", f"{r.program.code} {r.program.name}"],
                ["Prepared by", person(change.proposer)],
                ["Records as of", fmt(ctx.now(), ctx.tz)],
                ["Decision" if done else "Decision needed", case.decision_needed],
            ],
            widths=(1.3, 5.4),
            summary="Document details",
        ),
        Heading("Recommendation"),
        Para(case.recommendation),
        Heading("Problem"),
        Para(case.gap),
    ]
    if r.reference:
        ref = r.reference
        blocks += [
            Para(f"“{ref.original_note}”", "quote"),
            Para(
                f"{ref.code}, noted {fmt(ref.observed_on, ctx.tz)} in {ref.area}. "
                f"Not recorded: {', '.join(ref.missing_fields)}."
            ),
            Para("Questions the record leaves open:"),
            Bullets(list(ref.open_questions)),
        ]
    blocks += [
        Heading("Scope"),
        Para(case.objective),
        Para(f"Teams affected: {', '.join(case.affected_teams)}."),
        Para("This proposal covers recordkeeping. It does not change how site hazards are controlled."),
        Heading("Current and proposed workflow"),
        Grid(
            [[version.current_state, version.proposed_state]],
            ["Before the change" if done else "Current", "Adopted" if done else "Proposed"],
            (1, 1),
            "Current and proposed workflow",
        ),
    ]
    if base and target:
        blocks.append(Para("Attachment A holds the full procedure. Attachment B compares the wording by section."))
    comments = _feedback_grid(ctx, r)
    if comments:
        blocks += [
            Heading("Stakeholder feedback"),
            Para("Simulated comments from fictional reviewers. Each one applies to the revision shown.", "note"),
            comments,
        ]
    impacts = [
        ("People", version.impact_people), ("Process", version.impact_processes),
        ("Documents", version.impact_documentation), ("Training", version.impact_training),
        ("Safety and environment", version.impact_safety_environment), ("Risks", version.risk_summary),
        ("Rollback", version.rollback_plan),
    ]  # fmt: skip
    blocks += [
        Heading("Impact"),
        Grid(
            [[k, v or NOT_RECORDED] for k, v in impacts],
            widths=(1.3, 5.4),
            summary=f"Impact assessment of {change.code}",
        ),
        Heading("Rollout"),
        *_rollout(ctx, r, version),
        Heading("Measurement"),
        *([_measure_grid(s)] if s.measure else [Para("The measure is not available to this persona.")]),
        Heading("Review and approval record"),
    ]
    approvals = _review_rows(
        ctx,
        [
            (f"{change.code} version {version.version_number}", r.change_review),
            (f"{r.document.code} revision {target.version_label}" if r.document and target else "", r.revision_review),
        ],
    )
    blocks.append(
        Grid(approvals, ["Record", "Reviewer", "Decision", "Date"], (1.6, 2.6, 1.3, 1.2), "Review decisions")
        if approvals
        else Para("No review round has started.")
    )

    if r.document and target:
        blocks += [
            PageBreak(),
            Heading(f"Attachment A: {r.document.title}"),
            Grid(
                [[
                    r.document.code, target.version_label, cap(_revision_state(target)),
                    fmt(target.effective_date, ctx.tz) if target.effective_date else "Not effective",
                    f"Revision {base.version_label}" if base else "None",
                ]],
                ["Document", "Revision", "Status", "Effective", "Replaces"],
                (1, 0.9, 2, 1.4, 1.4),
                "Procedure control details",
            ),
            *from_markdown(target.body_markdown),
            Heading("Change history", 2),
            Grid(
                [
                    [
                        x.version_label,
                        cap(_revision_state(x) if x.status != RevisionStatus.WITHDRAWN else "withdrawn"),
                        fmt(x.published_at or x.submitted_at or x.created_at, ctx.tz),
                        x.change_summary,
                    ]
                    for x in r.revisions
                ],
                ["Revision", "Status", "Date", "What changed"],
                (0.8, 1.5, 1.1, 3.3),
                "Revision history of the procedure",
            ),
        ]  # fmt: skip
        if base:
            blocks += [PageBreak(), Heading("Attachment B: wording by section"), _side_by_side(base, target)]
    blocks += [
        PageBreak(),
        Heading("Attachment C: inspection record checklist"),
        Para("Use one sheet for each record. Edit the checks to suit the form in use."),
        _checklist(),
        *_example(ctx, r),
        PageBreak(),
        Heading("Attachment D: incident or near-miss report"),
        Para("Blank template. Record facts and roles. Leave out names of injured people and medical details."),
        _incident_form(),
    ]
    drafts = {c.audience.value: c for c in feedback.list_communications(ctx, change.id)}
    if drafts:
        blocks += [
            PageBreak(),
            Heading("Attachment E: draft messages"),
            Para("Not sent. For review with the proposal."),
        ]
        for audience, name in (("supervisors", "Announcement for supervisors"), ("workers", "Briefing for workers")):
            draft = drafts.get(audience)
            if draft:
                paragraphs = [Para(p.replace("\n", " ")) for p in draft.body.split("\n\n") if p.strip()]
                blocks += [Heading(name, 2), Para(draft.subject, "key"), *paragraphs]
    return DocumentModel(
        title=case.title,
        subtitle=f"Program improvement proposal, {change.code}",
        code=change.code,
        status=_change_status(change, version),
        generated_at=ctx.now(),
        blocks=blocks,
        subject=f"Program improvement proposal for {r.program.name}",
    )


# ---- committee packet ------------------------------------------------------------------------------------------
def _amendment(old: str, new: str) -> Block:
    rows = []
    for line in difflib.ndiff(old.splitlines(), new.splitlines()):
        text = re.sub(r"^(?:[-*]|\d+\.|#+)\s+", "", line[2:].strip())
        if text and line[:2] in ("+ ", "- "):
            rows.append(["Added" if line[0] == "+" else "Removed", text])
    if not rows:
        return Para("The wording did not change.")
    return Grid(rows, ["Change", "Text"], (0.9, 5.8), "Text added or removed by the amendment")


def packet(ctx: Ctx, meeting_id: uuid.UUID, revision: int | None = None) -> DocumentModel:
    """Agenda, minutes and follow-up for one meeting. The minutes keep the wording that was saved; the state of each
    action is shown apart from them."""
    db, tz = ctx.db, ctx.tz
    access.require(ctx, "committees.view")
    access.ensure_visible(ctx, Meeting, meeting_id)
    m = db.get(Meeting, meeting_id)
    assert m is not None
    minutes = list(
        db.scalars(
            select(MinutesRevision).where(MinutesRevision.meeting_id == m.id).order_by(MinutesRevision.revision_number)
        )
    )
    if revision is not None and revision not in {x.revision_number for x in minutes}:
        raise NotFound(f"{m.code} has no minutes revision {revision}")
    shown = [x for x in minutes if revision is None or x.revision_number <= revision]
    current = shown[-1] if shown else None
    agenda = db.scalars(select(AgendaItem).where(AgendaItem.meeting_id == m.id).order_by(AgendaItem.sequence)).all()
    attendees = db.scalars(select(MeetingAttendee).where(MeetingAttendee.meeting_id == m.id)).all()
    final = current is not None and current.status != MinutesStatus.DRAFT
    state = (
        "No minutes yet"
        if current is None
        else f"{'Final' if final else 'Draft'} minutes, revision {current.revision_number}"
    )
    author = db.get(User, current.author_id) if current else None
    blocks: list[Block] = [
        Grid(
            [
                ["Meeting", f"{m.code}, {fmt(m.scheduled_start, tz)}, {m.location or 'location not recorded'}"],
                ["Chair", person(m.committee.chair)],
                ["Minutes", state + (f", written by {person(author)}" if author else "")],
                ["Issued", fmt(current.finalized_at, tz) if current and current.finalized_at else "Not issued"],
            ],
            widths=(1.1, 5.6),
            summary="Meeting details",
        ),
        Heading("Agenda"),
        Grid(
            [
                [str(a.sequence), a.title + (f"\n{a.description}" if a.description else ""),
                 a.owner.job_title if a.owner else ""]
                for a in agenda
            ],
            ["No.", "Item", "Lead"],
            (0.5, 4.4, 1.8),
            "Agenda items with the role that leads each one",
        )
        if agenda
        else Para("No agenda has been saved."),
        Heading("Attendance"),
        Grid(
            [
                [person(a.user), cap(words(a.status))]
                for a in sorted(attendees, key=lambda a: a.user.display_name)
            ],
            ["Name and role", "Status"],
            (5.2, 1.5),
            "Attendance",
        )
        if attendees
        else Para("No attendance has been recorded."),
    ]  # fmt: skip
    if shown:
        first = shown[0]
        blocks += [
            Heading(f"Minutes, revision {first.revision_number}"),
            *from_markdown(first.body_markdown),
        ]
        for before, after in itertools.pairwise(shown):
            when = f"Issued {fmt(after.finalized_at, tz)}." if after.finalized_at else "Draft, not issued."
            reason = (after.amendment_reason or NOT_RECORDED).rstrip(".")
            blocks += [
                Heading(f"Amendment, revision {after.revision_number}"),
                Para(f"{when} Reason: {reason}."),
                _amendment(before.body_markdown, after.body_markdown),
            ]
    blocks += [Heading("Follow-up"), *_follow_up(ctx, m)]
    return DocumentModel(
        title=m.title,
        subtitle=f"Agenda, mock minutes and follow-up, {m.code}",
        code=m.code,
        status=state,
        generated_at=ctx.now(),
        blocks=blocks,
        subject=f"Committee packet for {m.committee.name}",
    )


def _state(a: Action) -> str:
    detail = cases.evidence_state(a)
    return detail if a.status == ActionStatus.VERIFIED else f"{cap(words(a.status))}. {detail}"


def _follow_up(ctx: Ctx, m: Meeting) -> list[Block]:
    decisions = ctx.db.scalars(
        select(MeetingDecision).where(MeetingDecision.meeting_id == m.id).order_by(MeetingDecision.code)
    ).all()
    if not decisions:
        return [Para("No decisions are recorded.")]
    actions: dict[uuid.UUID | None, list[Action]] = {}
    for a in ctx.db.scalars(
        select(Action)
        .where(Action.meeting_decision_id.in_([d.id for d in decisions]), access.scoped(ctx, Action))
        .order_by(Action.code)
    ):
        actions.setdefault(a.meeting_decision_id, []).append(a)
    ids = [d.id for d in decisions]
    any_action = set(ctx.db.scalars(select(Action.meeting_decision_id).where(Action.meeting_decision_id.in_(ids))))
    change = ctx.db.scalar(
        select(ChangeRequest)
        .join(ImprovementCase, ImprovementCase.change_id == ChangeRequest.id)
        .where(ImprovementCase.meeting_id == m.id, access.scoped(ctx, ChangeRequest))
    )
    rows = []
    for d in decisions:
        found = actions.get(d.id, [])
        for a in found:
            rows.append(
                [d.code, d.decision_text, f"{a.code}: {a.title}", a.assignee.job_title, fmt(a.due_date, ctx.tz),
                 _state(a)]
            )  # fmt: skip
        if not found:
            linked = "None. See the related change" if change else "None"
            if d.id in any_action:
                linked = "Linked action not available to this persona"
            rows.append([d.code, d.decision_text, linked, "", "", ""])
    return [
        Para(f"Status as of {fmt(ctx.now(), ctx.tz)}. This table is not part of the minutes.", "note"),
        Grid(
            rows,
            ["Decision", "Text", "Action", "Owner role", "Due", "Status now"],
            (0.75, 1.75, 1.5, 1.05, 0.8, 1.05),
            "Decisions with their linked action, owner role, due date and current status",
        ),
        *(
            [
                Para(
                    f"Related change: {change.code}, {change.title}. Owner {change.owner.job_title}. "
                    f"Status now: {words(change.status)}."
                )
            ]
            if change
            else []
        ),
    ]


# ---- committee briefing slides ---------------------------------------------------------------------------------
def briefing(ctx: Ctx, change_id: uuid.UUID, revision: int | None = None) -> DeckModel:
    access.require(ctx, "changes.view")
    change = change_service.get_change(ctx, change_id)
    if revision is None:
        version = change_service.latest_version(ctx, change.id)
    else:
        found = ctx.db.scalar(
            select(ChangeVersion).where(ChangeVersion.change_id == change.id, ChangeVersion.version_number == revision)
        )
        if found is None:
            raise NotFound(f"{change.code} has no version {revision}")
        version = found
    row = ctx.db.scalar(
        select(ImprovementCase).where(ImprovementCase.change_id == change.id, access.scoped(ctx, ImprovementCase))
    )
    r = cases.load(ctx, row) if row else None
    s = cases.summary(ctx, row) if row else None
    code, done = change.code, _decided(change)
    now = f"Records as of {fmt(ctx.now(), ctx.tz)}."
    slides: list[Slide] = []

    # 1. the gap
    m = s.measure if s else None
    ref = r.reference if r else None
    if ref:
        rows = [
            ["Original note", clip(ref.original_note, 220, ref.code)],
            ["Status in the source", f"“{ref.original_status}”"],
            ["Not recorded", cap(", ".join(ref.missing_fields))],
            ["Open question", clip(ref.open_questions[0], 200, ref.code) if ref.open_questions else "None"],
        ]
        lead = f"{ref.code}, {fmt(ref.observed_on, ctx.tz)}. The note says “{ref.original_status}” without support."
    else:
        rows = [["Reason", clip(version.reason, 400, code)], ["Current state", clip(version.current_state, 400, code)]]
        lead = f"{code}: {change.title}"
    baseline = None
    if m and m.baseline_denominator and r and r.improvement:
        baseline = float(r.improvement.baseline_value)
        rows.append(["Baseline", f"{m.baseline_numerator} of {m.baseline_denominator} reviewed submissions held "
                     f"complete records ({m.baseline_display}), {m.baseline_period}"])  # fmt: skip
    slides.append(
        Slide(
            "The record cannot show that the finding was dealt with" if ref else "Why a change is proposed",
            lead,
            Grid(rows, widths=(1.6, 7), summary="The record gap"),
            "Read the note aloud, then ask what a verifier could check. "
            + (f"The baseline comes from {m.code} and counts reviewed submissions. " if m else "")
            + "This is about the record. It does not say whether the site was safe.",
            source=now,
        )
    )

    # 2. the revision
    base, target = _revisions(r) if r else (None, None)
    if base and target and r and r.document:
        old, new = sections(base.body_markdown), sections(target.body_markdown)
        core: tuple[str, ...] = ("Record fields", "Review sequence", "Returning or reopening a record")
        changed = [k for k in core if k in new]
        changed = [k for k in changed if old.get(k) != new.get(k)] or list(new)[:3]
        grid = Grid(
            [[k, clip(old.get(k, "Not covered"), 260, r.document.code), clip(new[k], 420, r.document.code)]
             for k in changed],
            ["Section", f"Revision {base.version_label}", f"Revision {target.version_label}"],
            (1.5, 3.2, 5),
            "Procedure wording before and after",
        )  # fmt: skip
        lead = f"{r.document.code} {r.document.title}. Revision {target.version_label} is {_revision_state(target)}."
        document = ctx.db.get(Document, r.document.id)
        source = f"{document.code if document else ''} revisions {base.version_label} and {target.version_label}."
    else:
        grid = Grid(
            [[clip(version.current_state, 500, code), clip(version.proposed_state, 500, code)]],
            ["Current", "Proposed"], (1, 1), "Current and proposed method",
        )  # fmt: skip
        lead, source = change.title, now
    slides.append(
        Slide(
            "A finding closes only with evidence, a verifier and a date" if ref else "What would change",
            lead,
            grid,
            "Point to the evidence reference first. The return step answers the field reviewer, who asked who picks up "
            "a returned record."
            if ref
            else "Walk through the current method, then the proposed one.",
            source=source,
        )
    )

    # 3. the example, or the impact when there is none
    action = r.action if r else None
    if action:
        rows = [
            [str(x.attempt),
             f"{x.submitted_by.display_name}, {fmt(x.submitted_at, ctx.tz)}", x.evidence_reference or "None",
             f"{cap(words(x.decision))} by {x.reviewer.display_name}, {fmt(x.reviewed_at, ctx.tz)}"
             if x.reviewer else "Waiting for review",
             clip(x.decision_reason or "", 180, action.code)]
            for x in action.submissions[-5:]
        ] or [["0", "Nothing submitted yet", "None", "", ""]]  # fmt: skip
        slides.append(
            Slide(
                f"Worked example: {action.code}",
                f"{action.title}. Owner {person(action.assignee)}. Due {fmt(action.due_date, ctx.tz)}. "
                f"Status now: {words(action.status)}.",
                Grid(
                    rows,
                    ["Attempt", "Submitted by", "Evidence", "Decision", "Reason"],
                    (1.1, 2.1, 2.3, 2.5, 3.4),
                    f"Submissions for {action.code}",
                ),
                "Each attempt stays on the record with its own decision. The verifier did not do the work.",
                source=now,
            )
        )
    else:
        slides.append(
            Slide(
                "Impact and risks",
                f"From the impact assessment, version {version.version_number}.",
                Grid(
                    [
                        [k, clip(v or NOT_RECORDED, 260, code)]
                        for k, v in (
                            ("People", version.impact_people),
                            ("Process", version.impact_processes),
                            ("Training", version.impact_training),
                            ("Risks", version.risk_summary),
                        )
                    ],
                    widths=(1.4, 7),
                    summary="Impact assessment",
                ),
                "Ask each affected team whether the impact is complete.",
                source=now,
            )
        )

    # 4. the decision
    question = f"{code}: {change.title}" if done else f"Approve {code}: {change.title}?"
    if row and r and r.change:
        question = row.decision_needed
    timeline = (
        f"Follow-up period {fmt(change.follow_up_start, ctx.tz)} to {fmt(change.follow_up_end, ctx.tz)}"
        if change.follow_up_start
        else f"Target date {fmt(change.target_date, ctx.tz)}"
    )
    rows = [
        ["Owner", person(change.owner)],
        ["Timeline", timeline],
        ["Follow-up measure",
         f"{m.name}, same definition as the baseline. Illustrative target {m.target_display}" if m
         else clip(version.success_criteria or NOT_RECORDED, 260, code)],
        ["Result", (f"{m.result_display}, {m.result_numerator} of {m.result_denominator} reviewed submissions"
                    if m.result_display else "Pending. The follow-up period has not ended") if m else "Pending"],
        ["Status now", cap(words(change.status))],
    ]  # fmt: skip
    chart = None
    if m and baseline is not None and r and r.improvement:
        names, values = ["Baseline"], [baseline]
        if r.improvement.measurements:
            names.append("Follow-up")
            values.append(float(r.improvement.measurements[-1].value))
        names.append("Target")
        values.append(float(r.improvement.target_value))
        told = ", ".join(f"{n.lower()} {v:g}%" for n, v in zip(names, values, strict=True))
        chart = Bars(f"{m.name} (%)", names, values, f"Bar chart of {m.name.lower()}: {told}")
    slides.append(
        Slide(
            "Decision made and result"
            if done and change.status == ChangeStatus.CLOSED
            else "Decision made"
            if done
            else "Decision requested",
            clip(question, 260, code),
            Grid(rows, widths=(1.5, 4.4), summary="Owner, timeline and follow-up measure"),
            (
                "The target is illustrative. "
                + (
                    "The result covers few records and does not prove that the procedure caused the change."
                    if m and m.result_display
                    else "There is no result yet, so do not describe an improvement."
                )
            )
            + (
                f" Approved {fmt(change.approved_at, ctx.tz)}."
                if done
                else " Ask for approve, return with comments, or decline."
            ),
            chart,
            source=now,
        )
    )
    return DeckModel(
        title=f"{code}: {change.title}",
        code=code,
        status=_change_status(change, version),
        generated_at=ctx.now(),
        slides=slides,
        subject="Committee briefing",
    )


# ---- blank templates -------------------------------------------------------------------------------------------
def template(ctx: Ctx, name: str) -> DocumentModel:
    if name == "meeting-minutes":
        blocks: list[Block] = [
            Grid([[k, ""] for k in ("Committee", "Meeting reference", "Date, time and place", "Chair", "Minutes by",
                                    "Minutes revision and status", "Issue date")],
                 widths=(2, 4.7), summary="Meeting details", tall=True),
            Heading("Agenda"),
            Grid([[str(i), "", "", ""] for i in range(1, 6)], ["No.", "Item", "Lead role", "Source record"],
                 (0.5, 3.4, 1.4, 1.4), "Blank agenda", tall=True),
            Heading("Attendance"),
            Grid([["", "", ""] for _ in range(5)], ["Name", "Role", "Present, absent or apologies"], (2.3, 2.3, 2.1),
                 "Blank attendance list", tall=True),
            Heading("Discussion"),
            Para("One short paragraph for each agenda item. Say what was presented and what members agreed."),
            Heading("Decisions and follow-up"),
            Grid([["", "", "", "", ""] for _ in range(4)],
                 ["Decision ref.", "Decision", "Action ref.", "Owner role", "Due date"], (1, 2.6, 1, 1.2, 0.9),
                 "Blank decision table", tall=True),
            Heading("Open questions"),
            Bullets(["Question, who will answer it, and by when"]),
            Heading("Amendments"),
            Para("Leave the finalized text as it is. List each later correction with its reason, author and date."),
        ]  # fmt: skip
        title, subject = "Committee agenda and minutes", "Reusable template"
    elif name == "inspection-record":
        blocks = [
            Heading("Record checklist"),
            _checklist(),
            PageBreak(),
            Heading("Incident or near-miss report"),
            Para("Record facts and roles. Leave out names of injured people and medical details."),
            _incident_form(),
        ]
        title, subject = "Inspection record and incident report", "Reusable template"
    else:
        raise NotFound("Template not found")
    return DocumentModel(title, "Blank template", "Template", "Blank", ctx.now(), blocks, subject)
