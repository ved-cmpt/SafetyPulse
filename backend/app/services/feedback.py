"""Comments tied to one exact revision, and draft communications about a change."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.models import ChangeRequest, Communication, Document, DocumentRevision, ReviewRequest, RevisionFeedback
from app.models.enums import CommunicationAudience, FeedbackDisposition, Role
from app.services import access
from app.services.context import Ctx, bump, check_version, consume_record_quota, get_or_404
from app.services.records import audit, notify, snapshot
from app.services.refs import require_text

FIELDS = ["disposition", "response", "resulting_section", "resolved_revision_id"]


def list_feedback(ctx: Ctx, document_id: uuid.UUID) -> list[RevisionFeedback]:
    """Comments on revisions this persona may read. Viewers never see feedback: it discusses drafts."""
    access.ensure_visible(ctx, Document, document_id)
    if ctx.role == Role.VIEWER:
        return []
    return list(
        ctx.db.scalars(
            select(RevisionFeedback)
            .join(DocumentRevision, DocumentRevision.id == RevisionFeedback.revision_id)
            .where(RevisionFeedback.document_id == document_id, access.scoped(ctx, DocumentRevision))
            .order_by(RevisionFeedback.created_at, RevisionFeedback.id)
        ).all()
    )


def add_feedback(
    ctx: Ctx, revision: DocumentRevision, comment: str, *, review: ReviewRequest | None = None
) -> RevisionFeedback:
    text = require_text(comment, "comment", "Comment")
    row = RevisionFeedback(
        workspace_id=ctx.ws_id,
        document_id=revision.document_id,
        revision_id=revision.id,
        review_id=review.id if review else None,
        reviewer_id=ctx.user.id,
        reviewer_role=ctx.user.job_title,
        comment=text,
    )
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, "feedback_added", "document_revision", revision, note=text)
    return row


def create_feedback(ctx: Ctx, revision_id: uuid.UUID, comment: str) -> RevisionFeedback:
    access.require(ctx, "reviews.decide")
    access.ensure_visible(ctx, DocumentRevision, revision_id)
    revision = get_or_404(ctx, DocumentRevision, revision_id)
    consume_record_quota(ctx)
    row = add_feedback(ctx, revision, comment)
    doc = ctx.db.get(Document, revision.document_id)
    assert doc is not None
    notify(
        ctx.db,
        ctx.ws_id,
        {revision.editor_id},
        event_type="review_comment",
        title=f"Comment on {doc.code} revision {revision.version_label}",
        resource_type="document",
        resource_id=doc.id,
        link=f"/app/documents/{doc.id}",
        exclude=ctx.user.id,
    )
    return row


def respond(
    ctx: Ctx,
    feedback_id: uuid.UUID,
    *,
    response: str,
    disposition: FeedbackDisposition,
    resulting_section: str,
    resolved_revision_id: uuid.UUID | None,
    expected_version: int | None,
) -> RevisionFeedback:
    row = get_or_404(ctx, RevisionFeedback, feedback_id, lock=True)
    access.ensure_visible(ctx, DocumentRevision, row.revision_id)
    check_version(row, expected_version)
    revision = get_or_404(ctx, DocumentRevision, row.revision_id)
    if ctx.user.id != revision.editor_id and ctx.role not in (Role.HSE_COORDINATOR, Role.HSE_MANAGER):
        raise Forbidden("Only the revision editor or HSE coordination can answer this comment.")
    if ctx.user.id == row.reviewer_id:
        raise Forbidden("Someone else must answer your comment.", code="self_approval_forbidden")
    if disposition == FeedbackDisposition.OPEN:
        raise ValidationFailed("Choose how the comment was handled", field_errors={"disposition": "Required"})
    if resolved_revision_id is not None:
        target = get_or_404(ctx, DocumentRevision, resolved_revision_id)
        if target.document_id != row.document_id:
            raise ValidationFailed(
                "Choose a revision of the same document", field_errors={"resolved_revision_id": "Different document"}
            )
    before = snapshot(row, FIELDS)
    row.response = require_text(response, "response", "Response")
    row.disposition = disposition
    row.resulting_section = resulting_section.strip()
    row.resolved_revision_id = resolved_revision_id
    row.responded_by_id = ctx.user.id
    row.responded_at = ctx.now()
    bump(row)
    audit(
        ctx,
        "feedback_answered",
        "document_revision",
        revision,
        before=before,
        after=snapshot(row, FIELDS),
        note=row.response,
    )
    ctx.db.flush()
    ctx.db.refresh(row)
    return row


def list_communications(ctx: Ctx, change_id: uuid.UUID) -> list[Communication]:
    access.ensure_visible(ctx, ChangeRequest, change_id)
    return list(
        ctx.db.scalars(
            select(Communication)
            .where(Communication.change_id == change_id, Communication.workspace_id == ctx.ws_id)
            .order_by(Communication.audience)
        ).all()
    )


def save_communication(
    ctx: Ctx,
    change_id: uuid.UUID,
    audience: CommunicationAudience,
    *,
    subject: str,
    body: str,
    expected_version: int | None,
) -> Communication:
    from app.services.changes import get_change

    change = get_change(ctx, change_id, lock=True)
    if ctx.user.id not in (change.proposer_id, change.owner_id) and ctx.role not in (
        Role.HSE_COORDINATOR,
        Role.HSE_MANAGER,
    ):
        raise Forbidden("Only the change owner, proposer or HSE coordination can edit draft communications.")
    if change.closed_at is not None:
        raise Conflict("The change is closed, so its communications are read-only.", code="read_only")
    row = ctx.db.scalar(
        select(Communication)
        .where(Communication.change_id == change_id, Communication.audience == audience)
        .with_for_update()
    )
    before = None
    if row is None:
        if expected_version:
            raise NotFound("Draft not found")
        consume_record_quota(ctx)
        row = Communication(workspace_id=ctx.ws_id, change_id=change_id, audience=audience, version=0)
        ctx.db.add(row)
    else:
        check_version(row, expected_version)
        before = {"subject": row.subject, "body": row.body}
    row.subject = require_text(subject, "subject", "Subject")
    row.body = require_text(body, "body", "Message")
    row.updated_by_id = ctx.user.id
    bump(row)
    ctx.db.flush()
    audit(
        ctx,
        "communication_draft",
        "change_request",
        change,
        before=before,
        after={"audience": audience.value, "subject": row.subject, "body": row.body},
    )
    ctx.db.refresh(row)
    return row
