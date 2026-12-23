"""Change management.

draft -> submitted -> impact_assessment -> stakeholder_review -> approved | rejected
approved -> implementation -> effectiveness_review -> closed;   withdrawn from early states.

* Proposal content lives in immutable-once-frozen versions; edits after review need a new version,
  which starts a new review round (approvals bind to the version's content hash).
* Impact assessment + success criteria + effectiveness plan are required before stakeholder review.
* Approval needs required reviewers plus an independent HSE manager final approver.
* Approval never publishes documents: starting implementation creates linked actions and linked
  draft document revisions that follow their own review/publication workflow.
* Closure needs: effectiveness result recorded, required actions verified (canceled actions count
  only as manager-approved exceptions), required document revisions published (or a documented
  closure exception), and an HSE manager independent of the proposer and owner.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select

from app.core.clock import long_date
from app.core.errors import Conflict, Forbidden, ValidationFailed, invalid_transition
from app.models import (
    ChangeAffectedDepartment,
    ChangeAffectedDocument,
    ChangeAffectedProgram,
    ChangeRequest,
    ChangeVersion,
    DocumentRevision,
    ReviewRequest,
)
from app.models.enums import (
    REVIEW_OPEN,
    ActionSource,
    ChangeStatus,
    Priority,
    ReviewStatus,
    ReviewTargetType,
    RevisionStatus,
    Role,
)
from app.schemas.work import (
    ActionCreate,
    ChangeContent,
    ChangeCreate,
    ChangeTransition,
    ChangeUpdate,
    ChangeVersionCreate,
    ClosureCheck,
)
from app.services import access, actions, documents, reviews
from app.services.context import Ctx, bump, check_version, consume_record_quota, get_or_404
from app.services.records import audit, next_code, notify, snapshot
from app.services.refs import department_ref, document_ref, program_ref, require_text, user_ref

CONTENT_FIELDS = [
    "reason",
    "current_state",
    "proposed_state",
    "impact_people",
    "impact_processes",
    "impact_documentation",
    "impact_training",
    "impact_safety_environment",
    "risk_summary",
    "implementation_plan",
    "communication_training_needs",
    "rollback_plan",
    "effectiveness_review_plan",
    "success_criteria",
]
IMPACT_REQUIRED = {
    "impact_people": "Impact on people",
    "impact_processes": "Impact on processes",
    "impact_documentation": "Impact on documentation",
    "impact_training": "Impact on training",
    "impact_safety_environment": "Safety/environmental implications",
    "risk_summary": "Risk/concern summary",
    "implementation_plan": "Implementation plan",
    "success_criteria": "Success criteria",
    "effectiveness_review_plan": "Effectiveness review plan",
}
CHANGE_FIELDS = ["status", "title", "owner_id", "target_date", "decision_reason", "effectiveness_outcome"]
OWNER_ROLES = [Role.PROGRAM_OWNER, Role.HSE_COORDINATOR, Role.HSE_MANAGER]


def get_change(ctx: Ctx, change_id: uuid.UUID, *, lock: bool = False) -> ChangeRequest:
    access.ensure_visible(ctx, ChangeRequest, change_id)
    return get_or_404(ctx, ChangeRequest, change_id, lock=lock)


def latest_version(ctx: Ctx, change_id: uuid.UUID) -> ChangeVersion:
    version = ctx.db.scalar(
        select(ChangeVersion)
        .where(ChangeVersion.change_id == change_id)
        .order_by(ChangeVersion.version_number.desc())
        .limit(1)
    )
    assert version is not None
    return version


def version_hash(version: ChangeVersion, doc_ids: list[str], program_ids: list[str], dept_ids: list[str]) -> str:
    payload = {f: getattr(version, f) or "" for f in CONTENT_FIELDS}
    payload["documents"] = sorted(doc_ids)
    payload["programs"] = sorted(program_ids)
    payload["departments"] = sorted(dept_ids)
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _apply_content(ctx: Ctx, version: ChangeVersion, data: ChangeContent, *, only_set: bool) -> None:
    fields = data.model_dump(exclude_unset=only_set, include=set(CONTENT_FIELDS))
    for k, v in fields.items():
        setattr(version, k, v)
    sent = data.model_fields_set if only_set else set(type(data).model_fields)
    if {"affected_document_ids", "documents_requiring_revision"} & sent:
        ctx.db.execute(delete(ChangeAffectedDocument).where(ChangeAffectedDocument.change_version_id == version.id))
        requiring = set(data.documents_requiring_revision)
        for did in dict.fromkeys([*data.affected_document_ids, *data.documents_requiring_revision]):
            document_ref(ctx, did, "affected_document_ids")
            ctx.db.add(
                ChangeAffectedDocument(
                    workspace_id=ctx.ws_id,
                    change_version_id=version.id,
                    document_id=did,
                    requires_revision=did in requiring,
                )
            )
    if "affected_program_ids" in sent:
        ctx.db.execute(delete(ChangeAffectedProgram).where(ChangeAffectedProgram.change_version_id == version.id))
        for pid in dict.fromkeys(data.affected_program_ids):
            program_ref(ctx, pid, "affected_program_ids")
            ctx.db.add(ChangeAffectedProgram(workspace_id=ctx.ws_id, change_version_id=version.id, program_id=pid))
    if "affected_department_ids" in sent:
        ctx.db.execute(delete(ChangeAffectedDepartment).where(ChangeAffectedDepartment.change_version_id == version.id))
        for did in dict.fromkeys(data.affected_department_ids):
            department_ref(ctx, did, "affected_department_ids")
            ctx.db.add(
                ChangeAffectedDepartment(workspace_id=ctx.ws_id, change_version_id=version.id, department_id=did)
            )
    ctx.db.flush()
    _rehash(ctx, version)


def _rehash(ctx: Ctx, version: ChangeVersion) -> None:
    docs = [
        str(d)
        for d in ctx.db.scalars(
            select(ChangeAffectedDocument.document_id).where(ChangeAffectedDocument.change_version_id == version.id)
        )
    ]
    progs = [
        str(p)
        for p in ctx.db.scalars(
            select(ChangeAffectedProgram.program_id).where(ChangeAffectedProgram.change_version_id == version.id)
        )
    ]
    depts = [
        str(p)
        for p in ctx.db.scalars(
            select(ChangeAffectedDepartment.department_id).where(
                ChangeAffectedDepartment.change_version_id == version.id
            )
        )
    ]
    version.content_hash = version_hash(version, docs, progs, depts)


def create_change(ctx: Ctx, data: ChangeCreate) -> ChangeRequest:
    access.require(ctx, "changes.create")
    dept = department_ref(ctx, data.department_id)
    user_ref(ctx, data.owner_id, "owner_id", roles=OWNER_ROLES)
    consume_record_quota(ctx, 2)
    change = ChangeRequest(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "CHG"),
        title=data.title,
        proposer_id=ctx.user.id,
        owner_id=data.owner_id,
        department_id=dept.id,
        target_date=data.target_date,
        external_reference=data.external_reference or None,
        status=ChangeStatus.DRAFT,
    )
    ctx.db.add(change)
    ctx.db.flush()
    version = ChangeVersion(
        workspace_id=ctx.ws_id, change_id=change.id, version_number=1, content_hash="", created_by_id=ctx.user.id
    )
    ctx.db.add(version)
    ctx.db.flush()
    _apply_content(ctx, version, data, only_set=False)
    audit(ctx, "create", "change_request", change, after=snapshot(change, CHANGE_FIELDS))
    ctx.db.flush()
    return change


def _can_edit(ctx: Ctx, change: ChangeRequest) -> bool:
    return ctx.user.id in (change.proposer_id, change.owner_id) or ctx.role in (Role.HSE_COORDINATOR, Role.HSE_MANAGER)


def update_change(ctx: Ctx, change_id: uuid.UUID, data: ChangeUpdate) -> ChangeRequest:
    change = get_change(ctx, change_id, lock=True)
    check_version(change, data.expected_version)
    if change.status not in (ChangeStatus.DRAFT, ChangeStatus.IMPACT_ASSESSMENT):
        raise Conflict(
            "Change requests can be edited in draft or during impact assessment. Create a new version to revise.",
            code="read_only",
        )
    if change.status == ChangeStatus.IMPACT_ASSESSMENT:
        # HSE coordination completes the impact assessment on the submitted (not yet frozen) version
        access.require(ctx, "changes.assess")
    elif not _can_edit(ctx, change):
        raise Forbidden("Only the proposer, owner or HSE coordination can edit this change request.")
    before = snapshot(change, CHANGE_FIELDS)
    header = data.model_dump(exclude_unset=True, include={"title", "owner_id", "target_date"})
    if header and change.status != ChangeStatus.DRAFT:
        raise Conflict("Title, owner and target date can only change in draft.", code="read_only")
    if "owner_id" in header:
        user_ref(ctx, header["owner_id"], "owner_id", roles=OWNER_ROLES)
    for k, v in header.items():
        setattr(change, k, v)
    version = latest_version(ctx, change.id)
    if version.frozen_at is not None:
        raise Conflict("The current version is frozen; create a new version.", code="read_only")
    _apply_content(ctx, version, data, only_set=True)
    bump(change)
    audit(ctx, "update", "change_request", change, before=before, after=snapshot(change, CHANGE_FIELDS))
    ctx.db.flush()
    return change


def create_version(ctx: Ctx, change_id: uuid.UUID, data: ChangeVersionCreate) -> ChangeRequest:
    change = get_change(ctx, change_id, lock=True)
    check_version(change, data.expected_version)
    if not _can_edit(ctx, change):
        raise Forbidden("Only the proposer, owner or HSE coordination can revise this change request.")
    if change.status not in (ChangeStatus.IMPACT_ASSESSMENT, ChangeStatus.REJECTED, ChangeStatus.DRAFT):
        raise Conflict(
            "A new version can be created after changes are requested or the proposal is rejected.",
            code="invalid_transition",
        )
    prev = latest_version(ctx, change.id)
    if prev.frozen_at is None and change.status in (ChangeStatus.DRAFT, ChangeStatus.IMPACT_ASSESSMENT):
        raise Conflict("The current draft version is still editable; edit it instead.", code="invalid_transition")
    consume_record_quota(ctx)
    version = ChangeVersion(
        workspace_id=ctx.ws_id,
        change_id=change.id,
        version_number=prev.version_number + 1,
        content_hash="",
        created_by_id=ctx.user.id,
        revision_note=data.revision_note,
    )
    for f in CONTENT_FIELDS:
        setattr(version, f, getattr(prev, f))
    ctx.db.add(version)
    ctx.db.flush()
    # carry affected records forward unless the client replaces them
    for d in prev.affected_documents:
        ctx.db.add(
            ChangeAffectedDocument(
                workspace_id=ctx.ws_id,
                change_version_id=version.id,
                document_id=d.document_id,
                requires_revision=d.requires_revision,
            )
        )
    for p in prev.affected_programs:
        ctx.db.add(ChangeAffectedProgram(workspace_id=ctx.ws_id, change_version_id=version.id, program_id=p.program_id))
    for dp in prev.affected_departments:
        ctx.db.add(
            ChangeAffectedDepartment(
                workspace_id=ctx.ws_id, change_version_id=version.id, department_id=dp.department_id
            )
        )
    ctx.db.flush()
    _apply_content(ctx, version, data, only_set=True)
    before = snapshot(change, CHANGE_FIELDS)
    change.status = ChangeStatus.DRAFT
    change.decision_reason = None
    bump(change)
    audit(
        ctx,
        "new_version",
        "change_request",
        change,
        before=before,
        after=snapshot(change, CHANGE_FIELDS),
        note=f"Version {version.version_number}: {data.revision_note}",
    )
    ctx.db.flush()
    return change


def closure_check(ctx: Ctx, change: ChangeRequest) -> ClosureCheck:
    total, verified, unresolved = actions.required_actions_status(ctx, change_request_id=change.id)
    blockers: list[str] = []
    if change.effectiveness_result is None:
        waiting = (
            f" The follow-up period ends on {long_date(change.follow_up_end)}."
            if change.follow_up_end and ctx.today() <= change.follow_up_end
            else ""
        )
        blockers.append("Effectiveness review result has not been recorded." + waiting)
    for a in unresolved:
        blockers.append(f"Required action {a.code} is {a.status.value.replace('_', ' ')} (must be verified).")
    if total == 0 and change.status in (ChangeStatus.IMPLEMENTATION, ChangeStatus.EFFECTIVENESS_REVIEW):
        blockers.append("No required implementation actions are linked to this change.")
    required_docs = 0
    published_docs = 0
    if change.approved_version_id:
        approved = ctx.db.get(ChangeVersion, change.approved_version_id)
        assert approved is not None
        for d in approved.affected_documents:
            if not d.requires_revision:
                continue
            required_docs += 1
            rev = ctx.db.scalar(
                select(DocumentRevision)
                .where(DocumentRevision.change_request_id == change.id, DocumentRevision.document_id == d.document_id)
                .order_by(DocumentRevision.revision_number.desc())
                .limit(1)
            )
            if rev is not None and rev.status in (RevisionStatus.EFFECTIVE, RevisionStatus.SUPERSEDED):
                published_docs += 1
            elif not change.closure_exception_rationale:
                label = (
                    f"revision {rev.version_label} is {rev.status.value.replace('_', ' ')}" if rev else "no revision"
                )
                blockers.append(f"Linked document revision not published ({label}).")
    return ClosureCheck(
        ready=not blockers,
        blockers=blockers,
        required_actions_total=total,
        required_actions_verified=verified,
        required_document_revisions=required_docs,
        published_document_revisions=published_docs,
        effectiveness_recorded=change.effectiveness_result is not None,
    )


def transition_change(ctx: Ctx, change_id: uuid.UUID, data: ChangeTransition) -> ChangeRequest:
    change = get_change(ctx, change_id, lock=True)
    check_version(change, data.expected_version)
    t = data.transition
    before = snapshot(change, CHANGE_FIELDS)
    version = latest_version(ctx, change.id)
    link = f"/app/changes/{change.id}"
    now = ctx.now()
    S = ChangeStatus

    if t == "submit":
        if change.status != S.DRAFT:
            raise invalid_transition(change.status, t)
        if not _can_edit(ctx, change):
            raise Forbidden("Only the proposer, owner or HSE coordination can submit this change.")
        missing = {
            f: "Required" for f in ("reason", "current_state", "proposed_state") if not getattr(version, f).strip()
        }
        if missing:
            raise ValidationFailed(
                "Reason, current state and proposed state are required to submit", field_errors=missing
            )
        change.status = S.SUBMITTED
        from app.models import User

        coordinators = ctx.db.scalars(
            select(User.id).where(User.workspace_id == ctx.ws_id, User.role == Role.HSE_COORDINATOR)
        ).all()
        notify(
            ctx.db,
            ctx.ws_id,
            set(coordinators),
            event_type="change_submitted",
            title=f"Change submitted for assessment: {change.code} {change.title}",
            resource_type="change_request",
            resource_id=change.id,
            link=link,
            exclude=ctx.user.id,
        )
    elif t == "begin_assessment":
        if change.status != S.SUBMITTED:
            raise invalid_transition(change.status, t)
        access.require(ctx, "changes.assess")
        change.status = S.IMPACT_ASSESSMENT
    elif t == "return_to_draft":
        if change.status not in (S.SUBMITTED, S.IMPACT_ASSESSMENT):
            raise invalid_transition(change.status, t)
        access.require(ctx, "changes.assess")
        change.decision_reason = require_text(data.reason, "reason", "Return reason")
        if version.frozen_at is None:
            change.status = S.DRAFT
        else:
            raise Conflict(
                "The current version is frozen after review; create a new version instead.", code="invalid_transition"
            )
        notify(
            ctx.db,
            ctx.ws_id,
            {change.proposer_id, change.owner_id},
            event_type="changes_requested",
            title=f"Change {change.code} returned to draft: {change.decision_reason[:80]}",
            resource_type="change_request",
            resource_id=change.id,
            link=link,
            exclude=ctx.user.id,
        )
    elif t == "send_for_review":
        if change.status != S.IMPACT_ASSESSMENT:
            raise invalid_transition(change.status, t)
        access.require(ctx, "changes.assess")
        if version.frozen_at is not None:
            raise Conflict(
                "This version was already reviewed; create a new version for another round.", code="stale_version"
            )
        missing = {f: f"{label} is required" for f, label in IMPACT_REQUIRED.items() if not getattr(version, f).strip()}
        if missing:
            raise ValidationFailed(
                "Complete the impact assessment and success criteria before review", field_errors=missing
            )
        if data.final_approver_id is None:
            raise ValidationFailed(
                "An HSE manager final approver is required", field_errors={"final_approver_id": "Required"}
            )
        access.require_independent(data.final_approver_id, change.proposer_id, change.owner_id, what="approve")
        _rehash(ctx, version)
        version.frozen_at = now
        change.status = S.STAKEHOLDER_REVIEW
        ctx.db.flush()
        reviews.create_review(
            ctx,
            target_type=ReviewTargetType.CHANGE_VERSION,
            target_id=version.id,
            title=f"{change.code} {change.title} - proposal v{version.version_number}",
            author_id=change.proposer_id,
            department_id=change.department_id,
            content_hash=version.content_hash,
            round_number=reviews.next_round(ctx, change_id=change.id),
            required_reviewer_ids=[r for r in data.reviewer_ids if r != change.owner_id] or data.reviewer_ids,
            consulted_ids=data.consulted_ids,
            final_approver_id=data.final_approver_id,
            due_date=data.due_date or (ctx.today() + timedelta(days=10)),
            message=data.reason or "",
            require_final_approver=True,
        )
    elif t == "reject":
        if change.status not in (S.IMPACT_ASSESSMENT, S.STAKEHOLDER_REVIEW):
            raise invalid_transition(change.status, t)
        access.require(ctx, "changes.decide")
        access.require_independent(ctx.user.id, change.proposer_id, change.owner_id, what="reject")
        change.decision_reason = require_text(data.reason, "reason", "Rejection reason")
        for rr in ctx.db.scalars(
            select(ReviewRequest)
            .join(ChangeVersion, ChangeVersion.id == ReviewRequest.change_version_id)
            .where(ChangeVersion.change_id == change.id, ReviewRequest.status.in_(list(REVIEW_OPEN)))
        ):
            rr.status = ReviewStatus.CANCELED
            rr.cancel_reason = f"Change rejected: {change.decision_reason}"
            rr.completed_at = now
            bump(rr)
        change.status = S.REJECTED
        notify(
            ctx.db,
            ctx.ws_id,
            {change.proposer_id, change.owner_id},
            event_type="change_decision",
            title=f"Change {change.code} rejected",
            body=change.decision_reason,
            resource_type="change_request",
            resource_id=change.id,
            link=link,
            priority=Priority.HIGH,
            exclude=ctx.user.id,
        )
    elif t == "withdraw":
        if change.status not in (S.DRAFT, S.SUBMITTED, S.IMPACT_ASSESSMENT, S.REJECTED):
            raise invalid_transition(change.status, t)
        if not (ctx.user.id in (change.proposer_id, change.owner_id) or ctx.role == Role.HSE_MANAGER):
            raise Forbidden("Only the proposer, owner or an HSE manager can withdraw this change.")
        change.decision_reason = require_text(data.reason, "reason", "Withdrawal reason")
        change.status = S.WITHDRAWN
    elif t == "start_implementation":
        if change.status != S.APPROVED:
            raise invalid_transition(change.status, t)
        if not _can_edit(ctx, change):
            raise Forbidden("Only the change owner or HSE coordination can start implementation.")
        existing, _, _ = actions.required_actions_status(ctx, change_request_id=change.id)
        if not data.actions and not existing:
            raise ValidationFailed(
                "Define at least one implementation action", field_errors={"actions": "At least one action is required"}
            )
        change.status = S.IMPLEMENTATION
        change.implementation_started_at = now
        ctx.db.flush()
        for a in data.actions:
            actions.create_action(
                ctx,
                ActionCreate(
                    title=a.title,
                    source_type=ActionSource.CHANGE_REQUEST,
                    source_id=change.id,
                    assignee_id=a.assignee_id,
                    due_date=a.due_date,
                    priority=a.priority,
                    completion_criteria=a.completion_criteria,
                    is_required=a.is_required,
                ),
                skip_capability=True,
            )
        approved = ctx.db.get(ChangeVersion, change.approved_version_id)
        assert approved is not None
        for d in approved.affected_documents:
            if d.requires_revision:
                doc = document_ref(ctx, d.document_id)
                rev = documents.create_revision_for_change(ctx, doc, change.code, change.id)
                if rev is not None:
                    notify(
                        ctx.db,
                        ctx.ws_id,
                        {doc.owner_id},
                        event_type="assignment",
                        title=f"Revise {doc.code} for change {change.code}",
                        resource_type="document",
                        resource_id=doc.id,
                        link=f"/app/documents/{doc.id}",
                        exclude=ctx.user.id,
                    )
    elif t == "begin_effectiveness_review":
        if change.status != S.IMPLEMENTATION:
            raise invalid_transition(change.status, t)
        if not _can_edit(ctx, change):
            raise Forbidden("Only the change owner or HSE coordination can begin the effectiveness review.")
        if change.follow_up_end and data.effectiveness_due_date and data.effectiveness_due_date <= change.follow_up_end:
            raise ValidationFailed(
                f"The review must be due after the follow-up period ends on {long_date(change.follow_up_end)}",
                field_errors={"effectiveness_due_date": "Choose a date after the follow-up period"},
            )
        change.status = S.EFFECTIVENESS_REVIEW
        change.effectiveness_due_date = data.effectiveness_due_date or (
            change.follow_up_end + timedelta(days=7)
            if change.follow_up_end
            else change.effectiveness_due_date or (ctx.today() + timedelta(days=30))
        )
    elif t == "record_effectiveness":
        if change.status != S.EFFECTIVENESS_REVIEW:
            raise invalid_transition(change.status, t)
        if not _can_edit(ctx, change):
            raise Forbidden("Only the change owner or HSE coordination can record the effectiveness review.")
        if change.follow_up_end and ctx.today() <= change.follow_up_end:
            raise Conflict(
                f"The follow-up period runs until {long_date(change.follow_up_end)}. "
                "The outcome stays pending until it has ended.",
                code="follow_up_open",
            )
        change.effectiveness_result = require_text(
            data.effectiveness_result, "effectiveness_result", "Effectiveness result"
        )
        if data.effectiveness_outcome is None:
            raise ValidationFailed("Choose an outcome", field_errors={"effectiveness_outcome": "Required"})
        change.effectiveness_outcome = data.effectiveness_outcome
        change.effectiveness_reviewed_by_id = ctx.user.id
        change.effectiveness_reviewed_at = now
    elif t == "close":
        if change.status != S.EFFECTIVENESS_REVIEW:
            raise invalid_transition(change.status, t)
        access.require(ctx, "changes.close")
        access.require_independent(ctx.user.id, change.proposer_id, change.owner_id, what="close")
        if data.closure_exception_rationale:
            change.closure_exception_rationale = data.closure_exception_rationale.strip()
        check = closure_check(ctx, change)
        if not check.ready:
            raise Conflict(
                "Change cannot be closed yet: " + " ".join(check.blockers),
                code="closure_blocked",
                details={"blockers": check.blockers},
            )
        change.status = S.CLOSED
        change.closed_by_id = ctx.user.id
        change.closed_at = now
        notify(
            ctx.db,
            ctx.ws_id,
            {change.proposer_id, change.owner_id},
            event_type="change_decision",
            title=f"Change {change.code} closed",
            resource_type="change_request",
            resource_id=change.id,
            link=link,
            exclude=ctx.user.id,
        )
    else:
        raise invalid_transition(change.status, t)

    bump(change)
    audit(
        ctx,
        f"transition:{t}",
        "change_request",
        change,
        before=before,
        after=snapshot(change, CHANGE_FIELDS),
        note=data.reason,
    )
    ctx.db.flush()
    return change


def version_count(ctx: Ctx, change_id: uuid.UUID) -> int:
    return int(
        ctx.db.scalar(select(func.count()).select_from(ChangeVersion).where(ChangeVersion.change_id == change_id)) or 0
    )
