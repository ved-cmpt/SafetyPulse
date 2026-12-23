"""Unified action tracking: open -> in_progress -> submitted -> verified (or rejected -> in_progress);
canceled only by an HSE manager with a reason. Verification is always independent and needs an evidence
reference. Each submission keeps its own record, so a return or a reopening never erases an earlier attempt."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select

from app.core.errors import Conflict, Forbidden, ValidationFailed, invalid_transition
from app.models import (
    Action,
    ActionEvent,
    ActionSubmission,
    ChangeRequest,
    Document,
    DocumentRevision,
    Improvement,
    Meeting,
    MeetingDecision,
    ObligationOccurrence,
    Program,
    ProgramReview,
    ReviewRequest,
)
from app.models.enums import (
    ACTION_TERMINAL,
    ActionSource,
    ActionStatus,
    ChangeStatus,
    ImprovementStatus,
    OccurrenceStatus,
    Priority,
    Role,
    SubmissionDecision,
)
from app.schemas.work import ActionCreate, ActionTransition, ActionUpdate, SourceRef
from app.services import access
from app.services.context import Ctx, bump, check_version, consume_record_quota, get_or_404
from app.services.records import audit, next_code, notify, snapshot
from app.services.refs import require_text, user_ref

ACTION_FIELDS = ["status", "assignee_id", "verifier_id", "due_date", "priority", "title"]
ASSIGNEE_ROLES = [Role.PROGRAM_OWNER, Role.HSE_COORDINATOR, Role.HSE_MANAGER, Role.STAKEHOLDER_REVIEWER]
VERIFIER_ROLES = [Role.HSE_COORDINATOR, Role.HSE_MANAGER]


def get_action(ctx: Ctx, action_id: uuid.UUID, *, lock: bool = False) -> Action:
    access.ensure_visible(ctx, Action, action_id)
    return get_or_404(ctx, Action, action_id, lock=lock)


def resolve_source(ctx: Ctx, source_type: ActionSource, source_id: uuid.UUID) -> tuple[uuid.UUID | None, uuid.UUID]:
    """Validate the origin record and return (program_id, department_id) inherited from it."""
    db = ctx.db

    def scoped_get(model: Any) -> Any:
        obj = db.scalar(select(model).where(model.id == source_id, model.workspace_id == ctx.ws_id))
        if obj is None:
            raise ValidationFailed("Unknown origin record", field_errors={"source_id": "Unknown origin record"})
        return obj

    if source_type == ActionSource.PROGRAM_REVIEW:
        review = scoped_get(ProgramReview)
        program = db.get(Program, review.program_id)
        assert program is not None
        program_id, dept_id = program.id, program.department_id
    elif source_type == ActionSource.OBLIGATION_OCCURRENCE:
        occ = scoped_get(ObligationOccurrence)
        if occ.status == OccurrenceStatus.CANCELED:
            raise ValidationFailed("Origin occurrence was canceled", field_errors={"source_id": "Canceled"})
        program_id, dept_id = occ.program_id, occ.department_id
    elif source_type == ActionSource.MEETING_DECISION:
        decision = scoped_get(MeetingDecision)
        program_id, dept_id = decision.program_id, decision.department_id
    elif source_type == ActionSource.REVIEW_REQUEST:
        rr = scoped_get(ReviewRequest)
        program_id, dept_id = None, rr.department_id
        if rr.document_revision_id:
            rev = db.get(DocumentRevision, rr.document_revision_id)
            doc = db.get(Document, rev.document_id) if rev else None
            program_id = doc.program_id if doc else None
    elif source_type == ActionSource.CHANGE_REQUEST:
        change = scoped_get(ChangeRequest)
        if change.status not in (ChangeStatus.APPROVED, ChangeStatus.IMPLEMENTATION, ChangeStatus.EFFECTIVENESS_REVIEW):
            raise ValidationFailed(
                "Actions can only be raised from approved change requests",
                field_errors={"source_id": "Change request is not approved"},
            )
        program_id, dept_id = None, change.department_id
    elif source_type == ActionSource.IMPROVEMENT:
        imp = scoped_get(Improvement)
        if imp.status in (ImprovementStatus.PROPOSED, ImprovementStatus.COMPLETED):
            raise ValidationFailed(
                "Actions can only be raised from approved, active improvement initiatives",
                field_errors={"source_id": "Improvement is not active"},
            )
        program_id, dept_id = imp.program_id, imp.department_id
    else:  # pragma: no cover - enum exhaustive
        raise ValidationFailed("Unknown source type")
    if dept_id not in ctx.scope:
        raise ValidationFailed("Origin record is outside your scope", field_errors={"source_id": "Outside scope"})
    return program_id, dept_id


def _event(
    ctx: Ctx,
    action: Action,
    event_type: str,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    note: str = "",
    details: dict | None = None,
) -> None:
    ctx.db.add(
        ActionEvent(
            workspace_id=ctx.ws_id,
            action_id=action.id,
            event_type=event_type,
            actor_id=ctx.user.id,
            from_status=from_status,
            to_status=to_status,
            note=note,
            details=details,
            created_at=ctx.now(),
        )
    )


def create_action(ctx: Ctx, data: ActionCreate, *, skip_capability: bool = False) -> Action:
    if not skip_capability:
        access.require(ctx, "actions.create")
    program_id, dept_id = resolve_source(ctx, data.source_type, data.source_id)
    user_ref(ctx, data.assignee_id, "assignee_id", roles=ASSIGNEE_ROLES)
    if data.verifier_id is not None:
        user_ref(ctx, data.verifier_id, "verifier_id", roles=VERIFIER_ROLES)
        if data.verifier_id == data.assignee_id:
            raise ValidationFailed(
                "Verifier must be independent of the assignee",
                field_errors={"verifier_id": "Choose a different person"},
            )
    if data.due_date < ctx.today():
        raise ValidationFailed("Due date cannot be in the past", field_errors={"due_date": "In the past"})
    consume_record_quota(ctx)
    from app.models.work import ACTION_SOURCE_COLUMNS

    action = Action(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "ACT"),
        title=data.title,
        description=data.description,
        source_type=data.source_type,
        program_id=program_id,
        department_id=dept_id,
        assignee_id=data.assignee_id,
        verifier_id=data.verifier_id,
        created_by_id=ctx.user.id,
        priority=data.priority,
        due_date=data.due_date,
        completion_criteria=data.completion_criteria,
        category=data.category,
        is_required=data.is_required,
        external_reference=data.external_reference or None,
        status=ActionStatus.OPEN,
    )
    setattr(action, ACTION_SOURCE_COLUMNS[data.source_type], data.source_id)
    ctx.db.add(action)
    ctx.db.flush()
    _event(ctx, action, "created", to_status=ActionStatus.OPEN.value, note=data.title)
    audit(ctx, "create", "action", action, after=snapshot(action, ACTION_FIELDS))
    notify(
        ctx.db,
        ctx.ws_id,
        {action.assignee_id},
        event_type="assignment",
        title=f"Action assigned: {action.code} {action.title}",
        resource_type="action",
        resource_id=action.id,
        link=f"/app/actions/{action.id}",
        priority=action.priority,
        exclude=ctx.user.id,
    )
    return action


def update_action(ctx: Ctx, action_id: uuid.UUID, data: ActionUpdate) -> Action:
    action = get_action(ctx, action_id, lock=True)
    check_version(action, data.expected_version)
    if action.status in ACTION_TERMINAL:
        raise Conflict("Verified or canceled actions are read-only.", code="read_only")
    if not (ctx.user.id == action.created_by_id or ctx.role in (Role.HSE_COORDINATOR, Role.HSE_MANAGER)):
        raise Forbidden("Only the action creator or HSE coordination can edit this action.")
    before = snapshot(action, ACTION_FIELDS)
    fields = data.model_dump(exclude_unset=True, exclude={"expected_version", "change_reason"})
    if "assignee_id" in fields:
        user_ref(ctx, fields["assignee_id"], "assignee_id", roles=ASSIGNEE_ROLES)
    if fields.get("verifier_id") is not None:
        user_ref(ctx, fields["verifier_id"], "verifier_id", roles=VERIFIER_ROLES)
    if (
        fields.get("due_date") is not None
        and fields["due_date"] != action.due_date
        and fields["due_date"] < ctx.today()
    ):
        raise ValidationFailed("Due date cannot be in the past", field_errors={"due_date": "In the past"})
    new_assignee = fields.get("assignee_id", action.assignee_id)
    new_verifier = fields.get("verifier_id", action.verifier_id)
    if new_verifier is not None and new_verifier == new_assignee:
        raise ValidationFailed(
            "Verifier must be independent of the assignee", field_errors={"verifier_id": "Choose a different person"}
        )
    if ("assignee_id" in fields and fields["assignee_id"] != action.assignee_id) or (
        "due_date" in fields and fields["due_date"] != action.due_date
    ):
        require_text(data.change_reason, "change_reason", "A reason for the owner/due date change")
    for key, value in fields.items():
        setattr(action, key, value)
    bump(action)
    after = snapshot(action, ACTION_FIELDS)
    changed = {k: v for k, v in after.items() if before.get(k) != v}
    if "assignee_id" in changed:
        _event(
            ctx,
            action,
            "reassigned",
            note=data.change_reason or "",
            details={"from": before["assignee_id"], "to": after["assignee_id"]},
        )
        notify(
            ctx.db,
            ctx.ws_id,
            {action.assignee_id},
            event_type="assignment",
            title=f"Action assigned: {action.code} {action.title}",
            resource_type="action",
            resource_id=action.id,
            link=f"/app/actions/{action.id}",
            exclude=ctx.user.id,
        )
    if "due_date" in changed:
        _event(
            ctx,
            action,
            "due_date_changed",
            note=data.change_reason or "",
            details={"from": before["due_date"], "to": after["due_date"]},
        )
    if changed.keys() - {"assignee_id", "due_date"}:
        _event(ctx, action, "updated", details={k: changed[k] for k in changed.keys() - {"assignee_id", "due_date"}})
    kind = (
        "assignment_change" if "assignee_id" in changed else ("due_date_change" if "due_date" in changed else "update")
    )
    audit(ctx, kind, "action", action, before={k: before[k] for k in changed}, after=changed, note=data.change_reason)
    ctx.db.flush()
    return action


def transition_action(ctx: Ctx, action_id: uuid.UUID, data: ActionTransition) -> Action:
    action = get_action(ctx, action_id, lock=True)
    check_version(action, data.expected_version)
    t = data.transition
    before = snapshot(action, ACTION_FIELDS)
    frm = action.status
    now = ctx.now()
    link = f"/app/actions/{action.id}"

    if t == "start":
        if action.status != ActionStatus.OPEN:
            raise invalid_transition(action.status, t)
        if ctx.user.id != action.assignee_id:
            raise Forbidden("Only the assignee can start this action.")
        action.status = ActionStatus.IN_PROGRESS
    elif t == "submit":
        if action.status not in (ActionStatus.OPEN, ActionStatus.IN_PROGRESS):
            raise invalid_transition(action.status, t)
        if ctx.user.id != action.assignee_id:
            raise Forbidden("Only the assignee can submit this action for verification.")
        action.completion_summary = require_text(data.completion_summary, "completion_summary", "Completion summary")
        attempt = ActionSubmission(
            workspace_id=ctx.ws_id,
            action_id=action.id,
            attempt=len(action.submissions) + 1,
            summary=action.completion_summary,
            evidence_reference=(data.evidence_reference or "").strip() or None,
            submitted_by_id=ctx.user.id,
            submitted_at=now,
        )
        ctx.db.add(attempt)
        action.status = ActionStatus.SUBMITTED
        action.submitted_at = now
        action.submitted_by_id = ctx.user.id
        from app.models import User

        recipients: set[uuid.UUID | None] = {action.verifier_id}
        if action.verifier_id is None:
            recipients = set(
                ctx.db.scalars(
                    select(User.id).where(User.workspace_id == ctx.ws_id, User.role == Role.HSE_COORDINATOR)
                ).all()
            )
        notify(
            ctx.db,
            ctx.ws_id,
            recipients,
            event_type="verification_request",
            title=f"Verify action {action.code}: {action.title}",
            resource_type="action",
            resource_id=action.id,
            link=link,
            priority=Priority.HIGH,
            exclude=ctx.user.id,
        )
    elif t in ("verify", "reject"):
        if action.status != ActionStatus.SUBMITTED:
            raise invalid_transition(action.status, t)
        access.require(ctx, "actions.verify")
        if action.verifier_id and ctx.user.id != action.verifier_id and ctx.role != Role.HSE_MANAGER:
            raise Forbidden("This action has a named verifier; only they (or an HSE manager) can decide.")
        access.require_independent(ctx.user.id, action.assignee_id, action.submitted_by_id, what="verify")
        submission = action.submissions[-1] if action.submissions else None
        if submission is None or submission.decision is not None:
            raise Conflict("This action has no submission waiting for review.", code="invalid_transition")
        if t == "verify" and not submission.evidence_reference:
            raise Conflict(
                "The submission has no evidence reference, so it cannot be verified. Return it with a reason.",
                code="evidence_missing",
            )
        if t == "reject":
            require_text(data.reason, "reason", "Rejection reason")
        submission.reviewer_id = ctx.user.id
        submission.reviewed_at = now
        if t == "verify":
            submission.decision = SubmissionDecision.VERIFIED
            action.status = ActionStatus.VERIFIED
            action.verified_at = now
            action.verified_by_id = ctx.user.id
            title = f"Action {action.code} verified"
            event = "approval_granted"
        else:
            reason = require_text(data.reason, "reason", "Rejection reason")
            submission.decision = SubmissionDecision.RETURNED
            submission.decision_reason = reason
            action.status = ActionStatus.IN_PROGRESS
            title = f"Action {action.code} returned: {reason[:80]}"
            event = "changes_requested"
        notify(
            ctx.db,
            ctx.ws_id,
            {action.assignee_id},
            event_type=event,
            title=title,
            resource_type="action",
            resource_id=action.id,
            link=link,
            exclude=ctx.user.id,
        )
    elif t == "reopen":
        if action.status != ActionStatus.VERIFIED:
            raise invalid_transition(action.status, t)
        access.require(ctx, "actions.verify")
        access.require_independent(ctx.user.id, action.assignee_id, what="reopen")
        require_text(data.reason, "reason", "Reason for reopening")
        change = ctx.db.get(ChangeRequest, action.change_request_id) if action.change_request_id else None
        improvement = ctx.db.get(Improvement, action.improvement_id) if action.improvement_id else None
        if (change and change.status == ChangeStatus.CLOSED) or (
            improvement and improvement.status == ImprovementStatus.COMPLETED
        ):
            raise Conflict(
                "The record this action belongs to is closed. Raise a follow-up action instead.",
                code="origin_closed",
            )
        # The earlier submission and its verification stay in the submission history.
        action.status = ActionStatus.IN_PROGRESS
        action.reopened_count += 1
        action.verified_at = None
        action.verified_by_id = None
        notify(
            ctx.db,
            ctx.ws_id,
            {action.assignee_id},
            event_type="changes_requested",
            title=f"Action {action.code} reopened: {(data.reason or '')[:80]}",
            resource_type="action",
            resource_id=action.id,
            link=link,
            exclude=ctx.user.id,
        )
    elif t == "cancel":
        if action.status in ACTION_TERMINAL:
            raise invalid_transition(action.status, t)
        access.require(ctx, "actions.cancel")
        access.require_independent(ctx.user.id, action.assignee_id, what="cancel")
        action.cancel_reason = require_text(data.reason, "reason", "Cancellation reason")
        action.canceled_by_id = ctx.user.id
        action.status = ActionStatus.CANCELED
    else:
        raise invalid_transition(action.status, t)

    bump(action)
    _event(
        ctx,
        action,
        t,
        from_status=frm.value,
        to_status=action.status.value,
        note=data.reason or data.completion_summary or "",
    )
    audit(
        ctx,
        "verification" if t == "verify" else f"transition:{t}",
        "action",
        action,
        before=before,
        after=snapshot(action, ACTION_FIELDS),
        note=data.reason,
    )
    ctx.db.flush()
    ctx.db.refresh(action, ["submissions"])
    return action


def is_overdue(action: Action, today: date) -> bool:
    return action.status not in ACTION_TERMINAL and action.due_date < today


def resolve_sources(ctx: Ctx, actions: list[Action]) -> dict[uuid.UUID, SourceRef]:
    """Batch-load origin labels for a list of actions (one query per source type)."""
    from app.models.work import ACTION_SOURCE_COLUMNS

    ids: dict[ActionSource, set[uuid.UUID]] = defaultdict(set)
    for a in actions:
        ids[a.source_type].add(getattr(a, ACTION_SOURCE_COLUMNS[a.source_type]))
    labels: dict[tuple[ActionSource, uuid.UUID], tuple[str, str, str]] = {}
    db = ctx.db
    if ids[ActionSource.PROGRAM_REVIEW]:
        for r, p in db.execute(
            select(ProgramReview, Program)
            .join(Program, Program.id == ProgramReview.program_id)
            .where(ProgramReview.id.in_(ids[ActionSource.PROGRAM_REVIEW]))
        ):
            labels[(ActionSource.PROGRAM_REVIEW, r.id)] = (
                r.code,
                f"Program review of {p.code}",
                f"/app/programs/{p.id}",
            )
    if ids[ActionSource.OBLIGATION_OCCURRENCE]:
        for o in db.scalars(
            select(ObligationOccurrence).where(ObligationOccurrence.id.in_(ids[ActionSource.OBLIGATION_OCCURRENCE]))
        ):
            labels[(ActionSource.OBLIGATION_OCCURRENCE, o.id)] = (
                o.code,
                f"Obligation gap: {o.obligation.title}",
                f"/app/occurrences/{o.id}",
            )
    if ids[ActionSource.MEETING_DECISION]:
        for d, m in db.execute(
            select(MeetingDecision, Meeting)
            .join(Meeting, Meeting.id == MeetingDecision.meeting_id)
            .where(MeetingDecision.id.in_(ids[ActionSource.MEETING_DECISION]))
        ):
            labels[(ActionSource.MEETING_DECISION, d.id)] = (d.code, f"Decision at {m.title}", f"/app/meetings/{m.id}")
    if ids[ActionSource.REVIEW_REQUEST]:
        for rr in db.scalars(select(ReviewRequest).where(ReviewRequest.id.in_(ids[ActionSource.REVIEW_REQUEST]))):
            labels[(ActionSource.REVIEW_REQUEST, rr.id)] = (rr.code, f"Review: {rr.title}", f"/app/reviews/{rr.id}")
    if ids[ActionSource.CHANGE_REQUEST]:
        for c in db.scalars(select(ChangeRequest).where(ChangeRequest.id.in_(ids[ActionSource.CHANGE_REQUEST]))):
            labels[(ActionSource.CHANGE_REQUEST, c.id)] = (c.code, f"Change: {c.title}", f"/app/changes/{c.id}")
    if ids[ActionSource.IMPROVEMENT]:
        for i in db.scalars(select(Improvement).where(Improvement.id.in_(ids[ActionSource.IMPROVEMENT]))):
            labels[(ActionSource.IMPROVEMENT, i.id)] = (i.code, f"Improvement: {i.title}", f"/app/improvements/{i.id}")
    out: dict[uuid.UUID, SourceRef] = {}
    for a in actions:
        sid = getattr(a, ACTION_SOURCE_COLUMNS[a.source_type])
        code, label, link = labels.get((a.source_type, sid), ("?", "Origin record", ""))
        out[a.id] = SourceRef(type=a.source_type, id=sid, code=code, label=label, link=link)
    return out


def required_actions_status(ctx: Ctx, **source: uuid.UUID) -> tuple[int, int, list[Action]]:
    """(required non-canceled total, verified count, unresolved actions) for a parent record."""
    ((col, value),) = source.items()
    rows = list(ctx.db.scalars(select(Action).where(getattr(Action, col) == value, Action.is_required.is_(True))))
    relevant = [a for a in rows if a.status != ActionStatus.CANCELED]
    verified = [a for a in relevant if a.status == ActionStatus.VERIFIED]
    unresolved = [a for a in relevant if a.status != ActionStatus.VERIFIED]
    return len(relevant), len(verified), unresolved
