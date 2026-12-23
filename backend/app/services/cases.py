"""The documented improvement case and the review queue, both read from saved records.

Every linked record is checked on its own. A record the persona may not open is reported as restricted
instead of being described, and the response counts how many were left out."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import select

from app.core import clock
from app.core.errors import NotFound
from app.models import (
    Action,
    ActionSubmission,
    ChangeRequest,
    ChangeVersion,
    Document,
    DocumentRevision,
    EvidenceSubmission,
    ExternalReference,
    Improvement,
    ImprovementCase,
    Meeting,
    MeetingDecision,
    ObligationOccurrence,
    Program,
    ReviewAssignment,
    ReviewRequest,
    User,
)
from app.models.enums import (
    ACTION_TERMINAL,
    OCCURRENCE_TERMINAL,
    REVIEW_OPEN,
    ActionStatus,
    AssignmentKind,
    CaseKind,
    ChangeStatus,
    ImprovementStatus,
    MeetingStatus,
    OccurrenceStatus,
    RevisionStatus,
    Role,
    SubmissionDecision,
)
from app.schemas.cases import (
    CaseMeasure,
    CaseOut,
    CaseStage,
    CaseStep,
    CaseSummary,
    QueueItem,
    ReviewQueue,
    StageFact,
)
from app.schemas.common import ProgramRef, UserRef
from app.services import access
from app.services import changes as change_service
from app.services.context import Ctx
from app.services.metrics import Filters, MetricQueries

MEASURE_LIMITS = (
    "The count is small and covers one program, so a single record moves the rate by several points. "
    "The measure shows whether records are complete. It does not show that the work was adequate or that "
    "the procedure caused a change."
)
HISTORICAL_NOTE = "Historical note, not a closed record"


def words(value: Any) -> str:
    return str(getattr(value, "value", value)).replace("_", " ")


def fmt(d: date | datetime | None, tz: str) -> str:
    if d is None:
        return "not recorded"
    if isinstance(d, datetime):
        d = clock.local_date_of(d, tz)
    return clock.long_date(d)


def times(n: int) -> str:
    return "Once" if n == 1 else "Twice" if n == 2 else f"{n} times"


@dataclass
class CaseRecords:
    """Linked records after an access check on each one. ``None`` means the persona may not open it."""

    case: ImprovementCase
    program: Program
    reference: ExternalReference | None
    meeting: Meeting | None
    next_meeting: Meeting | None
    decisions: list[MeetingDecision]
    action: Action | None
    change: ChangeRequest | None
    change_version: ChangeVersion | None
    change_review: ReviewRequest | None
    change_actions: list[Action]
    document: Document | None
    effective: DocumentRevision | None
    proposed: DocumentRevision | None
    revisions: list[DocumentRevision]
    revision_review: ReviewRequest | None
    improvement: Improvement | None

    @property
    def restricted(self) -> int:
        main = [self.reference, self.meeting, self.action, self.change, self.document, self.improvement]
        return sum(1 for r in main if r is None)


def _get(ctx: Ctx, model: Any, record_id: uuid.UUID | None) -> Any:
    if record_id is None:
        return None
    return ctx.db.scalar(select(model).where(model.id == record_id, access.scoped(ctx, model)))


def _latest_review(ctx: Ctx, *where: Any) -> ReviewRequest | None:
    return ctx.db.scalar(
        select(ReviewRequest)
        .where(access.scoped(ctx, ReviewRequest), *where)
        .order_by(ReviewRequest.created_at.desc(), ReviewRequest.code.desc())
        .limit(1)
    )


def get_case(ctx: Ctx, *, case_id: uuid.UUID | None = None, program_id: uuid.UUID | None = None) -> ImprovementCase:
    key = ImprovementCase.id == case_id if case_id else ImprovementCase.program_id == program_id
    case = ctx.db.scalar(select(ImprovementCase).where(key, access.scoped(ctx, ImprovementCase)))
    if case is None:
        raise NotFound("Case not found")
    return case


def load(ctx: Ctx, case: ImprovementCase) -> CaseRecords:
    db = ctx.db
    program = db.get(Program, case.program_id)
    assert program is not None
    meeting = _get(ctx, Meeting, case.meeting_id)
    change = _get(ctx, ChangeRequest, case.change_id)
    document = _get(ctx, Document, case.document_id)
    revisions: list[DocumentRevision] = []
    if document is not None:
        revisions = list(
            db.scalars(
                select(DocumentRevision)
                .where(DocumentRevision.document_id == document.id, access.scoped(ctx, DocumentRevision))
                .order_by(DocumentRevision.revision_number)
            ).all()
        )
    effective = next((r for r in revisions if r.status == RevisionStatus.EFFECTIVE), None)
    open_states = (
        RevisionStatus.DRAFT,
        RevisionStatus.IN_REVIEW,
        RevisionStatus.CHANGES_REQUESTED,
        RevisionStatus.APPROVED,
    )
    proposed = next((r for r in reversed(revisions) if r.status in open_states), None)
    version = change_review = None
    change_actions: list[Action] = []
    if change is not None:
        version = change_service.latest_version(ctx, change.id)
        change_review = _latest_review(ctx, ReviewRequest.change_version_id == version.id)
        change_actions = list(
            db.scalars(
                select(Action)
                .where(Action.change_request_id == change.id, access.scoped(ctx, Action))
                .order_by(Action.code)
            ).all()
        )
    under_review = proposed or effective
    return CaseRecords(
        case=case,
        program=program,
        reference=_get(ctx, ExternalReference, case.external_reference_id),
        meeting=meeting,
        next_meeting=_get(ctx, Meeting, case.next_meeting_id),
        decisions=list(
            db.scalars(
                select(MeetingDecision).where(MeetingDecision.meeting_id == meeting.id).order_by(MeetingDecision.code)
            ).all()
        )
        if meeting
        else [],
        action=_get(ctx, Action, case.action_id),
        change=change,
        change_version=version,
        change_review=change_review,
        change_actions=change_actions,
        document=document,
        effective=effective,
        proposed=proposed,
        revisions=revisions,
        revision_review=_latest_review(ctx, ReviewRequest.document_revision_id == under_review.id)
        if under_review
        else None,
        improvement=_get(ctx, Improvement, case.improvement_id),
    )


def evidence_state(action: Action) -> str:
    """Verification evidence status used by the case, the queue and the workbook."""
    if not action.submissions:
        return "Not submitted"
    last = action.submissions[-1]
    if action.status == ActionStatus.VERIFIED:
        return "Verified with evidence" if last.evidence_reference else "Verified without an evidence reference"
    if last.decision == SubmissionDecision.RETURNED:
        return "Returned" if last.evidence_reference else "Returned: evidence reference missing"
    if last.decision is None:
        return "Awaiting review" if last.evidence_reference else "Awaiting review: evidence reference missing"
    return "Reopened"


# ---- review state helpers ----------------------------------------------------------------------------------
def pending_reviewers(review: ReviewRequest | None) -> list[ReviewAssignment]:
    """Who still has to decide, in the order the rules allow: required reviewers first, then the final approver."""
    if review is None or review.status not in REVIEW_OPEN:
        return []
    decided = {d.assignment_id for d in review.decisions}
    waiting = [a for a in review.assignments if a.id not in decided]
    required = [a for a in waiting if a.kind == AssignmentKind.REQUIRED]
    return required or [a for a in waiting if a.kind == AssignmentKind.FINAL_APPROVER]


def _review_text(ctx: Ctx, review: ReviewRequest | None) -> str:
    if review is None:
        return "No review round has started."
    names = {a.id: a.reviewer.display_name for a in review.assignments}
    done = [
        f"{names[d.assignment_id]} {'approved' if d.decision.value == 'approve' else 'asked for changes'} "
        f"on {fmt(d.decided_at, ctx.tz)}"
        for d in sorted(review.decisions, key=lambda d: d.decided_at)
    ]
    waiting = [a.reviewer.display_name for a in pending_reviewers(review)]
    text = f"{review.code}: " + ("; ".join(done) if done else "no decisions yet") + "."
    return text + (f" Waiting for {', '.join(waiting)}." if waiting else "")


# ---- stages ------------------------------------------------------------------------------------------------
def _restricted(key: str, title: str) -> CaseStage:
    return CaseStage(
        key=key, title=title, restricted=True, next_step="This persona does not have access to the record."
    )


def _stages(ctx: Ctx, r: CaseRecords) -> list[CaseStage]:
    tz = ctx.tz
    out: list[CaseStage] = []

    ref = r.reference
    if ref is None:
        out.append(_restricted("observation", "Observation"))
    else:
        out.append(
            CaseStage(
                key="observation",
                title="Observation",
                code=ref.code,
                status=HISTORICAL_NOTE,
                status_kind="exception",
                record_date=ref.observed_on,
                decision=f"The source record says “{ref.original_status}”. It is kept as a reference only.",
                evidence="Missing: " + ", ".join(ref.missing_fields) + "." if ref.missing_fields else "Complete.",
                review="No reviewer can be identified from the source record.",
                next_step="Taken to the committee as a gap in the record. It is never counted as closed or verified.",
                facts=[StageFact(label="Area", value=ref.area), StageFact(label="Source", value=ref.source_system)],
            )
        )

    m = r.meeting
    if m is None:
        out.append(_restricted("meeting", "Committee decision"))
    else:
        blocked = []
        if m.status == MeetingStatus.MINUTES_DRAFT:
            step = f"{m.committee.chair.display_name} reviews the draft minutes. The author cannot approve them."
            blocked = ["Minutes cannot be finalized until someone other than the author has reviewed them."]
        elif m.status == MeetingStatus.REVIEWED:
            step = "HSE coordination or the chair finalizes the minutes."
        else:
            step = "Finalized wording is fixed. A correction needs a separate amendment."
        out.append(
            CaseStage(
                key="meeting",
                title="Committee decision",
                code=m.code,
                link=f"/app/meetings/{m.id}",
                status=words(m.status),
                status_kind=m.status.value,
                record_date=clock.local_date_of(m.scheduled_start, tz),
                decision=" ".join(d.decision_text for d in r.decisions) or "No decision recorded.",
                evidence=", ".join(d.code for d in r.decisions) + ", each linked to its follow-up."
                if r.decisions
                else "",
                review=f"Reviewed {fmt(m.reviewed_at, tz)}, finalized {fmt(m.finalized_at, tz)}."
                if m.reviewed_at
                else "Minutes have not been reviewed yet.",
                next_step=step,
                blocked=blocked,
            )
        )

    a = r.action
    if a is None:
        out.append(_restricted("action", "Committee action"))
    else:
        last = a.submissions[-1] if a.submissions else None
        returns = [s for s in a.submissions if s.decision == SubmissionDecision.RETURNED]
        blocked = []
        if a.status == ActionStatus.VERIFIED:
            step = "Verified. It can be reopened with a reason if the evidence turns out to be wrong."
        elif a.status == ActionStatus.SUBMITTED:
            step = f"{a.verifier.display_name if a.verifier else 'HSE coordination'} checks the evidence."
            if last and not last.evidence_reference:
                blocked = ["Cannot be verified: the submission has no evidence reference."]
        else:
            step = f"{a.assignee.display_name} submits the review with an evidence reference by {fmt(a.due_date, tz)}."
            blocked = ["Cannot be verified: no submission is waiting for review."]
        reviewed = [
            f"Attempt {s.attempt} {words(s.decision)} by {s.reviewer.display_name} on {fmt(s.reviewed_at, tz)}"
            + (f": {s.decision_reason}" if s.decision_reason else "")
            for s in a.submissions
            if s.decision and s.reviewer
        ]
        out.append(
            CaseStage(
                key="action",
                title="Committee action",
                code=a.code,
                link=f"/app/actions/{a.id}",
                status=words(a.status),
                status_kind=a.status.value,
                record_date=clock.local_date_of(a.created_at, tz),
                decision=f"{a.title}. Owner {a.assignee.display_name}, due {fmt(a.due_date, tz)}.",
                evidence=(last.evidence_reference or "The latest submission has no evidence reference.")
                if last
                else "Nothing submitted yet.",
                review=". ".join(reviewed).replace("..", ".") if reviewed else "Not reviewed yet.",
                next_step=step,
                blocked=blocked,
                facts=[
                    StageFact(label="Status", value=evidence_state(a)),
                    *([StageFact(label="Returned", value=times(len(returns)))] if returns else []),
                    *([StageFact(label="Reopened", value=times(a.reopened_count))] if a.reopened_count else []),
                ],
            )
        )

    c, v = r.change, r.change_version
    if c is None or v is None:
        out.append(_restricted("change", "Change proposal"))
    else:
        closure = change_service.closure_check(ctx, c)
        waiting = pending_reviewers(r.change_review)
        steps = {
            ChangeStatus.STAKEHOLDER_REVIEW: (
                f"{waiting[0].reviewer.display_name} decides on version {v.version_number}."
                if waiting
                else "Waiting for review decisions."
            ),
            ChangeStatus.APPROVED: f"{c.owner.display_name} starts implementation and assigns the rollout actions.",
            ChangeStatus.IMPLEMENTATION: "Finish the rollout actions, publish the revision, then start follow-up.",
            ChangeStatus.EFFECTIVENESS_REVIEW: "Record the outcome after the follow-up period, then close.",
            ChangeStatus.CLOSED: "Closed. Further work needs a new action or change.",
        }
        out.append(
            CaseStage(
                key="change",
                title="Change proposal",
                code=c.code,
                link=f"/app/changes/{c.id}",
                status=words(c.status),
                status_kind=c.status.value,
                record_date=clock.local_date_of(c.created_at, tz),
                decision=v.proposed_state,
                evidence=f"Impact assessment, version {v.version_number}, "
                + (f"frozen {fmt(v.frozen_at, tz)}." if v.frozen_at else "still being drafted."),
                review=_review_text(ctx, r.change_review),
                next_step=steps.get(c.status, "Continue the change workflow."),
                blocked=[] if c.status == ChangeStatus.CLOSED else [f"Closure: {b}" for b in closure.blockers],
                facts=[
                    StageFact(
                        label="Rollout",
                        value=f"{closure.required_actions_verified} of {closure.required_actions_total} verified"
                        if closure.required_actions_total
                        else "No actions yet. They are assigned when implementation starts.",
                    )
                ],
            )
        )

    d = r.document
    if d is None:
        out.append(_restricted("procedure", "Procedure"))
    else:
        rev = r.proposed or r.effective
        blocked = []
        if r.proposed is not None:
            waiting = pending_reviewers(r.revision_review)
            if r.proposed.status == RevisionStatus.IN_REVIEW and waiting:
                step = f"{waiting[0].reviewer.display_name} reviews revision {r.proposed.version_label}."
            elif r.proposed.status == RevisionStatus.APPROVED:
                step = "HSE coordination publishes the approved revision."
            else:
                step = f"The editor submits revision {r.proposed.version_label} for review."
            if c is not None and c.status not in (ChangeStatus.IMPLEMENTATION, ChangeStatus.EFFECTIVENESS_REVIEW):
                blocked = [f"Cannot be published until {c.code} is approved and in implementation."]
        else:
            step = "The next scheduled review is due " + fmt(d.next_review_date, tz) + "."
        out.append(
            CaseStage(
                key="procedure",
                title="Procedure",
                code=d.code,
                link=f"/app/documents/{d.id}",
                status=f"revision {rev.version_label} {words(rev.status)}" if rev else "no published revision",
                status_kind=rev.status.value if rev else None,
                record_date=clock.local_date_of(rev.created_at, tz) if rev else None,
                decision=(rev.change_summary if rev else "") or d.title,
                evidence=f"{d.title}. In force: "
                + (f"revision {r.effective.version_label}." if r.effective else "no revision."),
                review=_review_text(ctx, r.revision_review)
                if ctx.role != Role.VIEWER
                else "Published after independent review.",
                next_step=step,
                blocked=blocked,
            )
        )

    i = r.improvement
    if i is None:
        out.append(_restricted("effectiveness", "Effectiveness review"))
    else:
        measure = _measure(ctx, r)
        assert measure is not None
        out.append(
            CaseStage(
                key="effectiveness",
                title="Effectiveness review",
                code=i.code,
                link=f"/app/improvements/{i.id}",
                status=words(i.status),
                status_kind=i.status.value,
                record_date=clock.local_date_of(i.created_at, tz),
                decision=measure.outcome,
                evidence=measure.result_source or f"Baseline only: {measure.baseline_source}.",
                review=f"Approved {fmt(i.approved_at, tz)}"
                + (f", completed {fmt(i.completed_at, tz)}." if i.completed_at else "."),
                next_step="Complete. Lessons are recorded on the initiative."
                if i.status == ImprovementStatus.COMPLETED
                else f"Calculate the result after the follow-up period ({measure.follow_up_period}).",
                blocked=["No result can be recorded before the follow-up period ends."] if measure.pending else [],
            )
        )
    return out


def _measure(ctx: Ctx, r: CaseRecords) -> CaseMeasure | None:
    i, c = r.improvement, r.change
    if i is None:
        return None
    last = i.measurements[-1] if i.measurements else None
    start, end = (c.follow_up_start, c.follow_up_end) if c else (None, None)
    follow_up = f"{fmt(start, ctx.tz)} to {fmt(end, ctx.tz)}" if start and end else "not set"
    if last is None:
        outcome = f"Pending. The follow-up period runs {follow_up}, so there is no result to report."
    else:
        outcome = (
            f"{i.metric_name}: {i.baseline_value.normalize():f}% in the baseline period and "
            f"{last.value.normalize():f}% in the follow-up period. Illustrative target "
            f"{i.target_value.normalize():f}%. Fictional results; they do not prove the procedure caused the change."
        )
    return CaseMeasure(
        code=i.code,
        name=i.metric_name,
        definition=i.metric_definition,
        baseline_display=f"{i.baseline_value.normalize():f}%",
        baseline_numerator=i.baseline_numerator,
        baseline_denominator=i.baseline_denominator,
        baseline_period=f"{fmt(i.baseline_period_start, ctx.tz)} to {fmt(i.baseline_period_end, ctx.tz)}",
        baseline_source=i.baseline_source,
        target_display=f"{i.target_value.normalize():f}%",
        follow_up_period=follow_up,
        result_display=f"{last.value.normalize():f}%" if last else None,
        result_numerator=last.numerator if last else None,
        result_denominator=last.denominator if last else None,
        result_source=last.source if last else None,
        outcome=outcome,
        pending=last is None,
        limits=MEASURE_LIMITS,
    )


# ---- guided steps ------------------------------------------------------------------------------------------
def _steps(ctx: Ctx, r: CaseRecords) -> list[CaseStep]:
    """The remaining work in the order the rules allow, with the persona who may do each part."""
    m, a, c, d, i = r.meeting, r.action, r.change, r.document, r.improvement
    if not (m and a and c and d and i):
        return []
    db = ctx.db
    out: list[CaseStep] = []

    def person(user_id: uuid.UUID | None) -> UserRef | None:
        user = db.get(User, user_id) if user_id else None
        return UserRef.model_validate(user) if user else None

    def step(key: str, title: str, detail: str, who: uuid.UUID | None, rec: Any, link: str, done: bool, **kw: Any):
        out.append(
            CaseStep(
                key=key, title=title, detail=detail, persona=person(who), code=rec.code, link=link, done=done, **kw
            )
        )

    act_link, mtg_link = f"/app/actions/{a.id}", f"/app/meetings/{m.id}"
    chg_link, doc_link, imp_link = f"/app/changes/{c.id}", f"/app/documents/{d.id}", f"/app/improvements/{i.id}"
    verified = a.status == ActionStatus.VERIFIED
    step(
        "resubmit",
        "Resubmit the action with evidence",
        "The first submission only said “resolved”. Submit again with an evidence reference.",
        a.assignee_id,
        a,
        act_link,
        a.status in (ActionStatus.SUBMITTED, ActionStatus.VERIFIED),
    )
    step(
        "verify",
        "Verify the action",
        "Someone other than the owner checks the evidence, then verifies or returns it with a reason.",
        a.verifier_id,
        a,
        act_link,
        verified,
        blocked=None
        if a.status in (ActionStatus.SUBMITTED, ActionStatus.VERIFIED)
        else "Nothing is waiting for review.",
    )
    reviewed = m.status in (MeetingStatus.REVIEWED, MeetingStatus.FINALIZED)
    chair = m.committee.chair_id
    step("minutes", "Review the draft minutes", "The author cannot approve them.", chair, m, mtg_link, reviewed)
    step(
        "finalize",
        "Finalize the minutes",
        "After this the wording is fixed. Later action updates do not alter it.",
        chair,
        m,
        mtg_link,
        m.status == MeetingStatus.FINALIZED,
        blocked=None if reviewed else "The minutes need an independent review first.",
    )
    approved_states = (
        ChangeStatus.APPROVED,
        ChangeStatus.IMPLEMENTATION,
        ChangeStatus.EFFECTIVENESS_REVIEW,
        ChangeStatus.CLOSED,
    )
    waiting = pending_reviewers(r.change_review)
    review_link = f"/app/reviews/{r.change_review.id}" if r.change_review else chg_link
    step(
        "approve_change",
        "Decide on the change",
        "Read the impact assessment and approve it or ask for changes.",
        waiting[0].reviewer_id if waiting else m.committee.chair_id,
        c,
        review_link,
        c.status in approved_states,
    )
    implementing = c.status in approved_states[1:]
    step(
        "implement",
        "Start implementation",
        "Assign the rollout actions with owners, due dates and acceptance criteria.",
        c.owner_id,
        c,
        chg_link,
        implementing,
        blocked=None if c.status in approved_states else f"{c.code} is not approved yet.",
    )
    rounds = r.revision_review
    decided = {x.assignment_id for x in rounds.decisions} if rounds else set()
    first_round = [x for x in rounds.assignments if x.kind == AssignmentKind.REQUIRED] if rounds else []
    others_waiting = any(x.id not in decided for x in first_round)
    last = [x for x in rounds.assignments if x.kind == AssignmentKind.FINAL_APPROVER] if rounds else []
    for a_ in [*first_round, *last]:
        final = a_.kind == AssignmentKind.FINAL_APPROVER
        step(
            f"review_{a_.id}",
            "Give final approval to the revision" if final else "Review the procedure revision",
            "Compare it with the version in force, then record a decision on this exact text.",
            a_.reviewer_id,
            d,
            f"/app/reviews/{a_.review_id}",
            a_.id in decided,
            blocked="The other reviewers decide first." if final and others_waiting else None,
        )
    published = r.proposed is None and any(x.change_request_id == c.id for x in r.revisions if x.published_at)
    publisher = m.committee.coordinator_id
    not_ready = "The revision needs its approvals first."
    if r.proposed is not None and r.proposed.status == RevisionStatus.APPROVED:
        not_ready = "" if implementing else f"{c.code} must be approved and in implementation."
    step(
        "publish",
        "Publish the revision",
        "The version in force is superseded and kept.",
        publisher,
        d,
        doc_link,
        published,
        blocked=None if published or not not_ready else not_ready,
    )
    required = [x for x in r.change_actions if x.is_required and x.status != ActionStatus.CANCELED]
    unresolved = [x for x in required if x.status != ActionStatus.VERIFIED]
    first = unresolved[0] if unresolved else None
    step(
        "rollout",
        "Complete the rollout actions",
        "Each one needs evidence and an independent verifier.",
        (first.verifier_id or publisher if first.status == ActionStatus.SUBMITTED else first.assignee_id)
        if first
        else c.owner_id,
        first or c,
        f"/app/actions/{first.id}" if first else chg_link,
        bool(required) and not unresolved,
        blocked=None if implementing else "Rollout actions are created when implementation starts.",
    )
    follow_up = c.status in (ChangeStatus.EFFECTIVENESS_REVIEW, ChangeStatus.CLOSED)
    step(
        "follow_up",
        "Start the follow-up period",
        "Move the change to effectiveness review.",
        c.owner_id,
        c,
        chg_link,
        follow_up,
        blocked=None if implementing else "Implementation has not started.",
    )
    ended = c.follow_up_end is None or ctx.today() > c.follow_up_end
    wait = None if ended else f"The follow-up period ends on {fmt(c.follow_up_end, ctx.tz)}. It cannot be skipped."
    step(
        "outcome",
        "Record the measured outcome",
        "The rate is calculated from reviewed submissions, using the baseline definition.",
        i.owner_id,
        i,
        imp_link,
        bool(i.measurements),
        blocked=wait,
    )
    step(
        "close",
        "Close the change",
        "Closure needs verified actions, a published revision and a recorded outcome.",
        chair,
        c,
        chg_link,
        c.status == ChangeStatus.CLOSED,
        blocked=None if c.status == ChangeStatus.CLOSED else "Blocked until the outcome is recorded.",
    )
    return out


def case_out(ctx: Ctx, case: ImprovementCase) -> CaseOut:
    program = ctx.db.get(Program, case.program_id)
    return CaseOut(
        id=case.id,
        kind=case.kind,
        title=case.title,
        program=ProgramRef.model_validate(program),
        link="/app/case" if case.kind == CaseKind.STARTING else "/app/case/completed",
    )


def list_cases(ctx: Ctx) -> list[CaseOut]:
    rows = ctx.db.scalars(select(ImprovementCase).where(access.scoped(ctx, ImprovementCase))).all()
    return [case_out(ctx, c) for c in sorted(rows, key=lambda c: c.kind != CaseKind.STARTING)]


def summary(ctx: Ctx, case: ImprovementCase) -> CaseSummary:
    r = load(ctx, case)
    ref = r.reference
    internal = r.change is not None  # the proposal text is part of the unpublished change record
    other = ctx.db.scalar(
        select(ImprovementCase).where(ImprovementCase.id != case.id, access.scoped(ctx, ImprovementCase)).limit(1)
    )
    return CaseSummary(
        id=case.id,
        kind=case.kind,
        title=case.title,
        program=ProgramRef.model_validate(r.program),
        as_of=ctx.now(),
        gap=case.gap if internal else None,
        objective=case.objective,
        recommendation=case.recommendation if internal else None,
        decision_needed=case.decision_needed if internal else None,
        affected_teams=list(case.affected_teams),
        original_note=ref.original_note if ref else None,
        original_status=ref.original_status if ref else None,
        missing_fields=list(ref.missing_fields) if ref else [],
        open_questions=list(ref.open_questions) if ref else [],
        stages=_stages(ctx, r),
        steps=_steps(ctx, r),
        measure=_measure(ctx, r),
        restricted_records=r.restricted,
        other_case=case_out(ctx, other) if other else None,
        document_id=r.document.id if r.document else None,
        meeting_id=r.meeting.id if r.meeting else None,
        change_id=r.change.id if r.change else None,
    )


# ---- review queue --------------------------------------------------------------------------------------------
QUEUE_FLAGS = ["open", "overdue", "returned", "missing_documentation", "reopened"]


def action_flags(a: Action, today: date) -> list[str]:
    flags = []
    is_open = a.status not in ACTION_TERMINAL
    last: ActionSubmission | None = a.submissions[-1] if a.submissions else None
    if is_open:
        flags.append("open")
        if a.due_date < today:
            flags.append("overdue")
        if last and last.decision == SubmissionDecision.RETURNED:
            flags.append("returned")
    if last and not last.evidence_reference and a.status != ActionStatus.CANCELED:
        flags.append("missing_documentation")
    if is_open and a.reopened_count:
        flags.append("reopened")
    return flags


def queue(ctx: Ctx, filters: Filters, flag: str | None = None) -> ReviewQueue:
    """Records that need follow-up. Flags can overlap; the total counts each record once."""
    access.require(ctx, "actions.view")
    db, today = ctx.db, ctx.today()
    q = MetricQueries(ctx, filters)
    items: list[QueueItem] = []
    actions = db.scalars(select(Action).where(*q.actions(), access.scoped(ctx, Action)).order_by(Action.due_date)).all()
    for a in actions:
        flags = action_flags(a, today)
        if flags:
            items.append(
                QueueItem(
                    record_id=a.id,
                    code=a.code,
                    kind="Action",
                    title=a.title,
                    owner=a.assignee.display_name,
                    due_date=a.due_date,
                    status=a.status.value,
                    flags=flags,
                    detail=evidence_state(a),
                    link=f"/app/actions/{a.id}",
                )
            )
    if access.can(ctx, "obligations.view"):
        occurrences = db.scalars(
            select(ObligationOccurrence)
            .where(
                *q.occurrences(),
                access.scoped(ctx, ObligationOccurrence),
                ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL)),
            )
            .order_by(ObligationOccurrence.due_date)
        ).all()
        with_evidence = set(
            db.scalars(
                select(EvidenceSubmission.occurrence_id).where(
                    EvidenceSubmission.occurrence_id.in_([o.id for o in occurrences])
                )
            ).all()
        )
        for o in occurrences:
            flags = ["open"]
            if o.due_date < today:
                flags.append("overdue")
            if o.status == OccurrenceStatus.RETURNED:
                flags.append("returned")
            if o.id not in with_evidence and o.due_date < today:
                flags.append("missing_documentation")
            # A future due date with nothing started is a schedule entry, not a follow-up item.
            if flags == ["open"] and o.status == OccurrenceStatus.NOT_STARTED:
                continue
            items.append(
                QueueItem(
                    record_id=o.id,
                    code=o.code,
                    kind="Obligation",
                    title=o.obligation.title,
                    owner=o.obligation.owner.display_name,
                    due_date=o.due_date,
                    status=o.status.value,
                    flags=flags,
                    detail="Evidence on file" if o.id in with_evidence else "No evidence submitted",
                    link=f"/app/occurrences/{o.id}",
                )
            )
    # Historical notes have no owner, so an owner filter leaves them out.
    if filters.owner_id is None:
        ref_where = [access.scoped(ctx, ExternalReference)]
        if filters.department_id:
            ref_where.append(ExternalReference.department_id == filters.department_id)
        if filters.program_id:
            ref_where.append(ExternalReference.program_id == filters.program_id)
        cases = {
            c.external_reference_id: c
            for c in db.scalars(select(ImprovementCase).where(access.scoped(ctx, ImprovementCase)))
        }
        for ref in db.scalars(select(ExternalReference).where(*ref_where).order_by(ExternalReference.code)).all():
            if not ref.missing_fields:
                continue
            case = cases.get(ref.id)
            items.append(
                QueueItem(
                    record_id=ref.id,
                    code=ref.code,
                    kind="Historical note",
                    title=ref.title,
                    owner="Not recorded",
                    due_date=None,
                    status="exception",
                    flags=["missing_documentation"],
                    detail="Missing " + ", ".join(ref.missing_fields),
                    link=case_out(ctx, case).link if case else "/app/case",
                )
            )
    counts = {f: sum(1 for i in items if f in i.flags) for f in QUEUE_FLAGS}
    total = len({i.record_id for i in items})
    if flag:
        items = [i for i in items if flag in i.flags]
    return ReviewQueue(
        as_of=today,
        items=items,
        total_records=total,
        counts=counts,
        note="A record can carry several flags. The total counts each record once.",
    )
