"""Stakeholder review rounds for document revisions and change proposal versions.

Rules:
* a review request targets exactly one immutable target version (content hash snapshot);
* required reviewers decide in parallel; an optional final approver (HSE manager) decides last;
* the author/requester can never be a reviewer or final approver;
* each decision binds to the reviewed content hash; a stale hash is rejected with 409;
* any "request changes" closes the round; resubmission opens a new round with fresh decisions;
* there is no direct status patch: only these commands change review state.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, select

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed, invalid_transition
from app.models import (
    ChangeRequest,
    ChangeVersion,
    Document,
    DocumentRevision,
    ReviewAssignment,
    ReviewComment,
    ReviewDecision,
    ReviewRequest,
)
from app.models.enums import (
    REVIEW_OPEN,
    AssignmentKind,
    ChangeStatus,
    Priority,
    ReviewDecisionType,
    ReviewStatus,
    ReviewTargetType,
    RevisionStatus,
    Role,
)
from app.services import access
from app.services.context import Ctx, bump, check_version, get_or_404
from app.services.records import audit, next_code, notify, snapshot
from app.services.refs import require_text, user_ref

REVIEWER_ROLES = [Role.STAKEHOLDER_REVIEWER, Role.HSE_COORDINATOR, Role.HSE_MANAGER, Role.PROGRAM_OWNER]
REVIEW_FIELDS = ["status", "round_number", "target_content_hash", "due_date", "cancel_reason"]


def get_review(ctx: Ctx, review_id: uuid.UUID, *, lock: bool = False) -> ReviewRequest:
    access.ensure_visible(ctx, ReviewRequest, review_id)
    return get_or_404(ctx, ReviewRequest, review_id, lock=lock)


def review_link(review: ReviewRequest) -> str:
    return f"/app/reviews/{review.id}"


def create_review(
    ctx: Ctx,
    *,
    target_type: ReviewTargetType,
    target_id: uuid.UUID,
    title: str,
    author_id: uuid.UUID,
    department_id: uuid.UUID,
    content_hash: str,
    round_number: int,
    required_reviewer_ids: list[uuid.UUID],
    consulted_ids: list[uuid.UUID],
    final_approver_id: uuid.UUID | None,
    due_date: date,
    message: str = "",
    require_final_approver: bool = False,
) -> ReviewRequest:
    access.require(ctx, "reviews.request")
    if not required_reviewer_ids:
        raise ValidationFailed(
            "At least one required reviewer is needed", field_errors={"reviewer_ids": "Choose at least one"}
        )
    if require_final_approver and final_approver_id is None:
        raise ValidationFailed(
            "This record requires HSE manager final approval",
            field_errors={"final_approver_id": "Choose an HSE manager as final approver"},
        )
    if due_date < ctx.today():
        raise ValidationFailed("Review due date cannot be in the past", field_errors={"due_date": "In the past"})
    everyone = [*required_reviewer_ids, *consulted_ids, *([final_approver_id] if final_approver_id else [])]
    if len(set(everyone)) != len(everyone):
        raise ValidationFailed(
            "Each reviewer can only be assigned once per round",
            field_errors={"reviewer_ids": "Duplicate reviewer"},
        )
    conflicted = {author_id, ctx.user.id} & set(everyone)
    if conflicted:
        raise ValidationFailed(
            "The author or requester cannot review their own submission",
            field_errors={"reviewer_ids": "Remove the author/requester from reviewers"},
        )
    for rid in [*required_reviewer_ids, *consulted_ids]:
        user_ref(ctx, rid, "reviewer_ids", roles=REVIEWER_ROLES)
    if final_approver_id:
        user_ref(ctx, final_approver_id, "final_approver_id", roles=[Role.HSE_MANAGER])

    review = ReviewRequest(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "REV"),
        target_type=target_type,
        document_revision_id=target_id if target_type == ReviewTargetType.DOCUMENT_REVISION else None,
        change_version_id=target_id if target_type == ReviewTargetType.CHANGE_VERSION else None,
        target_content_hash=content_hash,
        round_number=round_number,
        title=title,
        requester_id=ctx.user.id,
        author_id=author_id,
        department_id=department_id,
        due_date=due_date,
        status=ReviewStatus.REQUESTED,
        message=message,
    )
    ctx.db.add(review)
    ctx.db.flush()
    for rid in required_reviewer_ids:
        ctx.db.add(
            ReviewAssignment(workspace_id=ctx.ws_id, review_id=review.id, reviewer_id=rid, kind=AssignmentKind.REQUIRED)
        )
    for rid in consulted_ids:
        ctx.db.add(
            ReviewAssignment(
                workspace_id=ctx.ws_id, review_id=review.id, reviewer_id=rid, kind=AssignmentKind.CONSULTED
            )
        )
    if final_approver_id:
        ctx.db.add(
            ReviewAssignment(
                workspace_id=ctx.ws_id,
                review_id=review.id,
                reviewer_id=final_approver_id,
                kind=AssignmentKind.FINAL_APPROVER,
            )
        )
    ctx.db.flush()
    audit(ctx, "review_requested", "review_request", review, after=snapshot(review, REVIEW_FIELDS))
    notify(
        ctx.db,
        ctx.ws_id,
        set(required_reviewer_ids) | set(consulted_ids),
        event_type="review_request",
        title=f"Review requested ({review.code}, round {round_number}): {title}",
        resource_type="review_request",
        resource_id=review.id,
        link=review_link(review),
        priority=Priority.HIGH,
        dedupe_key=f"review_request:{review.id}",
        exclude=ctx.user.id,
    )
    ctx.db.refresh(review)
    return review


def current_target_hash(ctx: Ctx, review: ReviewRequest) -> str:
    if review.target_type == ReviewTargetType.DOCUMENT_REVISION:
        rev = ctx.db.get(DocumentRevision, review.document_revision_id)
        assert rev is not None
        return rev.content_hash
    ver = ctx.db.get(ChangeVersion, review.change_version_id)
    assert ver is not None
    return ver.content_hash


def _assignment_for(review: ReviewRequest, user_id: uuid.UUID) -> ReviewAssignment | None:
    return next((a for a in review.assignments if a.reviewer_id == user_id), None)


def decide(
    ctx: Ctx,
    review_id: uuid.UUID,
    *,
    decision: ReviewDecisionType,
    comment: str,
    content_hash: str,
    expected_version: int | None,
) -> ReviewRequest:
    review = get_review(ctx, review_id, lock=True)
    access.require(ctx, "reviews.decide")
    check_version(review, expected_version)
    if review.status not in REVIEW_OPEN:
        raise Conflict(f"This review round is {review.status.value}; decisions are closed.", code="review_closed")
    assignment = _assignment_for(review, ctx.user.id)
    if assignment is None:
        raise Forbidden("You are not assigned to this review.")
    if assignment.kind == AssignmentKind.CONSULTED:
        raise Forbidden("Consulted stakeholders can comment but do not make blocking decisions.")
    access.require_independent(ctx.user.id, review.author_id, review.requester_id, what="approve")
    already = ctx.db.scalar(select(ReviewDecision.id).where(ReviewDecision.assignment_id == assignment.id))
    if already:
        raise Conflict("You have already recorded a decision for this round.", code="already_decided")
    live_hash = current_target_hash(ctx, review)
    if content_hash != review.target_content_hash or content_hash != live_hash:
        raise Conflict(
            "The content you reviewed is no longer the version under review. Reload and review the current version.",
            code="stale_version",
            details={"reviewed_hash": content_hash, "current_hash": live_hash},
        )
    if decision == ReviewDecisionType.REQUEST_CHANGES:
        comment = require_text(comment, "comment", "A reason for requesting changes")
    required = [a for a in review.assignments if a.kind == AssignmentKind.REQUIRED]
    decided = {d.assignment_id: d for d in review.decisions}
    if assignment.kind == AssignmentKind.FINAL_APPROVER and decision == ReviewDecisionType.APPROVE:
        pending = [a for a in required if a.id not in decided]
        if pending:
            raise Conflict(
                "Final approval is only possible after all required reviewers have approved.",
                code="final_approval_blocked",
                details={"pending_reviewers": len(pending)},
            )

    before = snapshot(review, REVIEW_FIELDS)
    now = ctx.now()
    ctx.db.add(
        ReviewDecision(
            workspace_id=ctx.ws_id,
            review_id=review.id,
            assignment_id=assignment.id,
            reviewer_id=ctx.user.id,
            decision=decision,
            comment=comment or "",
            content_hash=content_hash,
            decided_at=now,
        )
    )
    ctx.db.flush()
    ctx.db.refresh(review)
    review.status = ReviewStatus.IN_REVIEW
    decided = {d.assignment_id: d for d in review.decisions}
    outcome: str | None = None
    if decision == ReviewDecisionType.REQUEST_CHANGES:
        review.status = ReviewStatus.CHANGES_REQUESTED
        review.completed_at = now
        outcome = "changes_requested"
    else:
        blocking = [a for a in review.assignments if a.kind != AssignmentKind.CONSULTED]
        if all(a.id in decided and decided[a.id].decision == ReviewDecisionType.APPROVE for a in blocking):
            review.status = ReviewStatus.APPROVED
            review.completed_at = now
            outcome = "approved"
    bump(review)
    audit(
        ctx,
        "approval" if decision == ReviewDecisionType.APPROVE else "changes_requested",
        "review_request",
        review,
        before=before,
        after=snapshot(review, REVIEW_FIELDS),
        note=comment or None,
    )
    if decision == ReviewDecisionType.REQUEST_CHANGES and review.document_revision_id is not None:
        from app.services.feedback import add_feedback

        reviewed = ctx.db.get(DocumentRevision, review.document_revision_id)
        assert reviewed is not None
        add_feedback(ctx, reviewed, comment, review=review)
    if outcome:
        _apply_outcome(ctx, review, outcome)
    elif decision == ReviewDecisionType.APPROVE:
        # when the last required reviewer approves, prompt the final approver
        final = next((a for a in review.assignments if a.kind == AssignmentKind.FINAL_APPROVER), None)
        if final and all(
            a.id in decided and decided[a.id].decision == ReviewDecisionType.APPROVE
            for a in review.assignments
            if a.kind == AssignmentKind.REQUIRED
        ):
            notify(
                ctx.db,
                ctx.ws_id,
                {final.reviewer_id},
                event_type="approval_requested",
                title=f"Final approval needed: {review.title}",
                resource_type="review_request",
                resource_id=review.id,
                link=review_link(review),
                priority=Priority.HIGH,
                dedupe_key=f"final_approval:{review.id}",
            )
    ctx.db.flush()
    return review


def _apply_outcome(ctx: Ctx, review: ReviewRequest, outcome: str) -> None:
    """Propagate an approved / changes-requested round to its target."""
    approved = outcome == "approved"
    if review.target_type == ReviewTargetType.DOCUMENT_REVISION:
        rev = ctx.db.scalar(
            select(DocumentRevision).where(DocumentRevision.id == review.document_revision_id).with_for_update()
        )
        assert rev is not None
        if rev.status != RevisionStatus.IN_REVIEW:
            raise Conflict("The revision is no longer in review.", code="stale_version")
        before = snapshot(rev, ["status"])
        rev.status = RevisionStatus.APPROVED if approved else RevisionStatus.CHANGES_REQUESTED
        if approved:
            rev.approved_at = ctx.now()
        bump(rev)
        audit(
            ctx,
            "approval" if approved else "changes_requested",
            "document_revision",
            rev,
            before=before,
            after=snapshot(rev, ["status"]),
        )
        doc = ctx.db.get(Document, rev.document_id)
        assert doc is not None
        link = f"/app/documents/{doc.id}"
        recipients = {rev.editor_id, review.requester_id, doc.owner_id}
        title = (
            f"{doc.code} revision {rev.version_label} approved - ready to publish"
            if approved
            else f"Changes requested on {doc.code} revision {rev.version_label}"
        )
        resource_type, resource_id = "document", doc.id
    else:
        version = ctx.db.get(ChangeVersion, review.change_version_id)
        assert version is not None
        change = ctx.db.scalar(select(ChangeRequest).where(ChangeRequest.id == version.change_id).with_for_update())
        assert change is not None
        if change.status != ChangeStatus.STAKEHOLDER_REVIEW:
            raise Conflict("The change request is no longer in stakeholder review.", code="stale_version")
        before = snapshot(change, ["status"])
        if approved:
            change.status = ChangeStatus.APPROVED
            change.approved_at = ctx.now()
            change.approved_version_id = version.id
        else:
            change.status = ChangeStatus.IMPACT_ASSESSMENT
            change.decision_reason = "Changes requested in stakeholder review; create a revised version."
        bump(change)
        audit(
            ctx,
            "approval" if approved else "changes_requested",
            "change_request",
            change,
            before=before,
            after=snapshot(change, ["status"]),
        )
        link = f"/app/changes/{change.id}"
        recipients = {change.owner_id, change.proposer_id, review.requester_id}
        title = (
            f"Change {change.code} approved (v{version.version_number})"
            if approved
            else f"Changes requested on change {change.code} v{version.version_number}"
        )
        resource_type, resource_id = "change_request", change.id
    notify(
        ctx.db,
        ctx.ws_id,
        recipients,
        event_type="approval_granted" if approved else "changes_requested",
        title=title,
        resource_type=resource_type,
        resource_id=resource_id,
        link=link,
        priority=Priority.HIGH,
        dedupe_key=f"review_outcome:{review.id}",
        exclude=ctx.user.id,
    )


def add_comment(ctx: Ctx, review_id: uuid.UUID, body: str) -> ReviewComment:
    review = get_review(ctx, review_id)
    body = require_text(body, "body", "Comment")
    if _assignment_for(review, ctx.user.id) is None and ctx.user.id not in (review.requester_id, review.author_id):
        raise Forbidden("Only assigned reviewers and the requester can comment on this review.")
    if review.status == ReviewStatus.CANCELED:
        raise Conflict("This review was canceled.", code="review_closed")
    comment = ReviewComment(workspace_id=ctx.ws_id, review_id=review.id, author_id=ctx.user.id, body=body)
    ctx.db.add(comment)
    ctx.db.flush()
    return comment


def cancel_review(ctx: Ctx, review_id: uuid.UUID, reason: str | None, expected_version: int | None) -> ReviewRequest:
    review = get_review(ctx, review_id, lock=True)
    check_version(review, expected_version)
    if review.status not in REVIEW_OPEN:
        raise invalid_transition(review.status, "cancel")
    if ctx.user.id != review.requester_id and ctx.role != Role.HSE_MANAGER:
        raise Forbidden("Only the requester or an HSE manager can cancel a review.")
    before = snapshot(review, REVIEW_FIELDS)
    review.status = ReviewStatus.CANCELED
    review.cancel_reason = require_text(reason, "reason", "Cancellation reason")
    review.completed_at = ctx.now()
    bump(review)
    _revert_target_on_cancel(ctx, review)
    audit(
        ctx,
        "transition:cancel",
        "review_request",
        review,
        before=before,
        after=snapshot(review, REVIEW_FIELDS),
        note=review.cancel_reason,
    )
    ctx.db.flush()
    return review


def _revert_target_on_cancel(ctx: Ctx, review: ReviewRequest) -> None:
    if review.target_type == ReviewTargetType.DOCUMENT_REVISION:
        rev = ctx.db.get(DocumentRevision, review.document_revision_id)
        if rev and rev.status == RevisionStatus.IN_REVIEW:
            rev.status = RevisionStatus.DRAFT
            bump(rev)
    else:
        version = ctx.db.get(ChangeVersion, review.change_version_id)
        change = ctx.db.get(ChangeRequest, version.change_id) if version else None
        if change and change.status == ChangeStatus.STAKEHOLDER_REVIEW:
            change.status = ChangeStatus.IMPACT_ASSESSMENT
            bump(change)


def cancel_open_reviews_for_revision(ctx: Ctx, revision_id: uuid.UUID, reason: str) -> None:
    for review in ctx.db.scalars(
        select(ReviewRequest).where(
            ReviewRequest.document_revision_id == revision_id, ReviewRequest.status.in_(list(REVIEW_OPEN))
        )
    ):
        review.status = ReviewStatus.CANCELED
        review.cancel_reason = reason
        review.completed_at = ctx.now()
        bump(review)


def next_round(ctx: Ctx, *, document_revision_id: uuid.UUID | None = None, change_id: uuid.UUID | None = None) -> int:
    if document_revision_id is not None:
        n = ctx.db.scalar(
            select(func.max(ReviewRequest.round_number)).where(
                ReviewRequest.document_revision_id == document_revision_id
            )
        )
    else:
        n = ctx.db.scalar(
            select(func.max(ReviewRequest.round_number))
            .join(ChangeVersion, ChangeVersion.id == ReviewRequest.change_version_id)
            .where(ChangeVersion.change_id == change_id)
        )
    return int(n or 0) + 1


def latest_approved_review_for_revision(ctx: Ctx, revision: DocumentRevision) -> ReviewRequest | None:
    return ctx.db.scalar(
        select(ReviewRequest)
        .where(
            ReviewRequest.document_revision_id == revision.id,
            ReviewRequest.status == ReviewStatus.APPROVED,
            ReviewRequest.target_content_hash == revision.content_hash,
        )
        .order_by(ReviewRequest.round_number.desc())
    )


def ensure_exists(ctx: Ctx, review_id: uuid.UUID) -> None:
    if ctx.db.get(ReviewRequest, review_id) is None:
        raise NotFound("Review not found")
