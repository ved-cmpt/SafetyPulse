"""Controlled documents and revision lifecycle.

draft -> in_review -> changes_requested -> (edit) -> in_review -> approved -> effective
-> superseded. Published revisions are immutable (DB trigger) and never hard-deleted.
At most one effective revision per document (partial unique index + row lock on publish).
"""

from __future__ import annotations

import difflib
import hashlib
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed, invalid_transition
from app.models import ChangeRequest, Document, DocumentRevision, User
from app.models.enums import (
    REVISION_OPEN,
    ChangeStatus,
    DocumentStatus,
    Priority,
    ReviewTargetType,
    RevisionStatus,
    Role,
)
from app.schemas.documents import (
    DocumentCreate,
    DocumentTransition,
    RevisionCreate,
    RevisionTransition,
    RevisionUpdate,
)
from app.services import access, reviews
from app.services.context import Ctx, bump, check_version, consume_record_quota, get_or_404
from app.services.records import audit, next_code, notify, snapshot
from app.services.refs import department_ref, program_ref, require_text, user_ref

TYPE_PREFIX = {
    "policy": "POL",
    "procedure": "PRC",
    "guideline": "GDL",
    "checklist": "CHK",
    "form": "FRM",
    "training_reference": "TRN",
}
# A revision raised for a change cannot get ahead of the decision on that change.
CHANGE_ALLOWS_PUBLICATION = {ChangeStatus.IMPLEMENTATION, ChangeStatus.EFFECTIVENESS_REVIEW, ChangeStatus.CLOSED}
REV_FIELDS = ["status", "revision_number", "content_hash", "effective_date", "published_at"]
DOC_FIELDS = ["status", "owner_id", "next_review_date", "archive_reason"]


def content_hash(body: str, summary: str) -> str:
    return hashlib.sha256(f"{summary}\n\x1e\n{body}".encode()).hexdigest()


def get_document(ctx: Ctx, document_id: uuid.UUID, *, lock: bool = False) -> Document:
    access.ensure_visible(ctx, Document, document_id)
    return get_or_404(ctx, Document, document_id, lock=lock)


def get_revision(ctx: Ctx, revision_id: uuid.UUID, *, lock: bool = False) -> DocumentRevision:
    access.ensure_visible(ctx, DocumentRevision, revision_id)
    return get_or_404(ctx, DocumentRevision, revision_id, lock=lock)


def effective_revision(ctx: Ctx, document_id: uuid.UUID) -> DocumentRevision | None:
    return ctx.db.scalar(
        select(DocumentRevision).where(
            DocumentRevision.document_id == document_id, DocumentRevision.status == RevisionStatus.EFFECTIVE
        )
    )


def open_revision(ctx: Ctx, document_id: uuid.UUID) -> DocumentRevision | None:
    return ctx.db.scalar(
        select(DocumentRevision).where(
            DocumentRevision.document_id == document_id, DocumentRevision.status.in_(list(REVISION_OPEN))
        )
    )


def create_document(ctx: Ctx, data: DocumentCreate) -> Document:
    access.require(ctx, "documents.create")
    dept = department_ref(ctx, data.department_id)
    program = program_ref(ctx, data.program_id)
    if program is not None and program.department_id != dept.id:
        raise ValidationFailed(
            "The program belongs to a different department",
            field_errors={"program_id": "Program department must match the document department"},
        )
    user_ref(ctx, data.owner_id, "owner_id", roles=[Role.PROGRAM_OWNER, Role.HSE_COORDINATOR, Role.HSE_MANAGER])
    consume_record_quota(ctx, 2)
    prefix = TYPE_PREFIX[data.doc_type.value]
    doc = Document(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, prefix),
        title=data.title,
        doc_type=data.doc_type,
        program_id=program.id if program else None,
        department_id=dept.id,
        owner_id=data.owner_id,
        classification=data.classification,
        review_interval_months=data.review_interval_months,
        requires_manager_signoff=data.requires_manager_signoff,
        status=DocumentStatus.DRAFT,
        created_by_id=ctx.user.id,
    )
    ctx.db.add(doc)
    ctx.db.flush()
    rev = DocumentRevision(
        workspace_id=ctx.ws_id,
        document_id=doc.id,
        revision_number=1,
        version_label="1.0",
        body_markdown=data.body_markdown,
        change_summary=data.change_summary or "Initial draft",
        content_hash=content_hash(data.body_markdown, data.change_summary or "Initial draft"),
        status=RevisionStatus.DRAFT,
        editor_id=ctx.user.id,
    )
    ctx.db.add(rev)
    ctx.db.flush()
    audit(ctx, "create", "document", doc, after=snapshot(doc, DOC_FIELDS))
    audit(ctx, "create", "document_revision", rev, after=snapshot(rev, REV_FIELDS))
    ctx.db.refresh(doc)
    return doc


def create_revision(ctx: Ctx, document_id: uuid.UUID, data: RevisionCreate) -> DocumentRevision:
    doc = get_document(ctx, document_id, lock=True)
    access.require(ctx, "documents.create")
    if doc.status == DocumentStatus.ARCHIVED:
        raise Conflict("Archived documents cannot be revised.", code="read_only")
    if open_revision(ctx, doc.id) is not None:
        raise Conflict(
            "This document already has an open revision. Continue that revision instead.", code="open_revision_exists"
        )
    return _new_revision(ctx, doc, data.change_summary, data.body_markdown)


def _new_revision(
    ctx: Ctx, doc: Document, summary: str, body: str | None, change_request_id: uuid.UUID | None = None
) -> DocumentRevision:
    current = effective_revision(ctx, doc.id)
    latest_number = (
        ctx.db.scalar(
            select(DocumentRevision.revision_number)
            .where(DocumentRevision.document_id == doc.id)
            .order_by(DocumentRevision.revision_number.desc())
            .limit(1)
        )
        or 0
    )
    text_body = body if body is not None else (current.body_markdown if current else "")
    if not text_body.strip():
        raise ValidationFailed("Revision text is required", field_errors={"body_markdown": "Required"})
    consume_record_quota(ctx)
    number = latest_number + 1
    rev = DocumentRevision(
        workspace_id=ctx.ws_id,
        document_id=doc.id,
        revision_number=number,
        version_label=f"{number}.0",
        body_markdown=text_body,
        change_summary=summary,
        content_hash=content_hash(text_body, summary),
        status=RevisionStatus.DRAFT,
        editor_id=ctx.user.id,
        supersedes_id=current.id if current else None,
        change_request_id=change_request_id,
    )
    ctx.db.add(rev)
    ctx.db.flush()
    audit(
        ctx,
        "create",
        "document_revision",
        rev,
        after=snapshot(rev, REV_FIELDS),
        note=f"Draft revision {rev.version_label} of {doc.code}",
    )
    return rev


def update_revision(ctx: Ctx, revision_id: uuid.UUID, data: RevisionUpdate) -> DocumentRevision:
    rev = get_revision(ctx, revision_id, lock=True)
    check_version(rev, data.expected_version)
    if rev.status not in (RevisionStatus.DRAFT, RevisionStatus.CHANGES_REQUESTED):
        raise Conflict("Only draft revisions (or revisions with changes requested) can be edited.", code="read_only")
    if rev.editor_id != ctx.user.id:
        raise Forbidden("Only the revision editor can change its text.")
    before = snapshot(rev, REV_FIELDS)
    if data.body_markdown is not None:
        rev.body_markdown = data.body_markdown
    if data.change_summary is not None:
        rev.change_summary = data.change_summary
    new_hash = content_hash(rev.body_markdown, rev.change_summary)
    if new_hash != rev.content_hash:
        # content changed: any earlier approvals are stale (bound to the old hash)
        rev.content_hash = new_hash
    bump(rev)
    audit(ctx, "update", "document_revision", rev, before=before, after=snapshot(rev, REV_FIELDS))
    ctx.db.flush()
    return rev


def transition_revision(ctx: Ctx, revision_id: uuid.UUID, data: RevisionTransition) -> DocumentRevision:
    rev = get_revision(ctx, revision_id, lock=True)
    check_version(rev, data.expected_version)
    doc = get_document(ctx, rev.document_id, lock=True)
    before = snapshot(rev, REV_FIELDS)
    t = data.transition

    if t == "submit":
        if rev.status not in (RevisionStatus.DRAFT, RevisionStatus.CHANGES_REQUESTED):
            raise invalid_transition(rev.status, t)
        if rev.editor_id != ctx.user.id and ctx.role not in (Role.HSE_COORDINATOR, Role.HSE_MANAGER):
            raise Forbidden("Only the editor or HSE coordination can submit this revision for review.")
        if doc.status == DocumentStatus.ARCHIVED:
            raise Conflict("Archived documents cannot be revised.", code="read_only")
        rev.status = RevisionStatus.IN_REVIEW
        rev.submitted_at = ctx.now()
        reviews.create_review(
            ctx,
            target_type=ReviewTargetType.DOCUMENT_REVISION,
            target_id=rev.id,
            title=f"{doc.code} {doc.title} - revision {rev.version_label}",
            author_id=rev.editor_id,
            department_id=doc.department_id,
            content_hash=rev.content_hash,
            round_number=reviews.next_round(ctx, document_revision_id=rev.id),
            required_reviewer_ids=data.reviewer_ids,
            consulted_ids=data.consulted_ids,
            final_approver_id=data.final_approver_id,
            due_date=data.due_date or (ctx.today() + timedelta(days=10)),
            message=data.message,
            require_final_approver=doc.requires_manager_signoff,
        )
    elif t == "publish":
        if rev.status != RevisionStatus.APPROVED:
            raise invalid_transition(rev.status, t)
        access.require(ctx, "documents.publish")
        approved = reviews.latest_approved_review_for_revision(ctx, rev)
        if approved is None:
            raise Conflict("No approved review exists for this exact revision content.", code="stale_version")
        if rev.change_request_id is not None:
            change = ctx.db.get(ChangeRequest, rev.change_request_id)
            if change is not None and change.status not in CHANGE_ALLOWS_PUBLICATION:
                raise Conflict(
                    f"This revision belongs to {change.code}, which is {change.status.value.replace('_', ' ')}. "
                    "It can be published once that change is approved and in implementation.",
                    code="change_not_approved",
                )
        _publish(ctx, doc, rev)
    elif t == "withdraw":
        if rev.status not in (
            RevisionStatus.DRAFT,
            RevisionStatus.CHANGES_REQUESTED,
            RevisionStatus.IN_REVIEW,
            RevisionStatus.APPROVED,
        ):
            raise invalid_transition(rev.status, t)
        if rev.editor_id != ctx.user.id and ctx.role != Role.HSE_MANAGER:
            raise Forbidden("Only the editor or an HSE manager can withdraw a revision.")
        reason = require_text(data.reason, "reason", "Withdrawal reason")
        reviews.cancel_open_reviews_for_revision(ctx, rev.id, f"Revision withdrawn: {reason}")
        rev.status = RevisionStatus.WITHDRAWN
        rev.withdrawn_reason = reason
    else:
        raise invalid_transition(rev.status, t)

    bump(rev)
    audit(
        ctx,
        "publication" if t == "publish" else f"transition:{t}",
        "document_revision",
        rev,
        before=before,
        after=snapshot(rev, REV_FIELDS),
        note=data.reason,
    )
    ctx.db.flush()
    return rev


def _publish(ctx: Ctx, doc: Document, rev: DocumentRevision) -> None:
    """Supersede the current effective revision and make ``rev`` effective in one transaction."""
    now = ctx.now()
    today = ctx.today()
    current = ctx.db.scalar(
        select(DocumentRevision)
        .where(DocumentRevision.document_id == doc.id, DocumentRevision.status == RevisionStatus.EFFECTIVE)
        .with_for_update()
    )
    if current is not None:
        current.status = RevisionStatus.SUPERSEDED
        current.superseded_at = now
        bump(current)
        ctx.db.flush()  # free the one-effective slot before the new revision takes it
        audit(
            ctx,
            "superseded",
            "document_revision",
            current,
            after={"status": "superseded", "superseded_by": rev.version_label},
        )
    rev.status = RevisionStatus.EFFECTIVE
    rev.published_at = now
    rev.published_by_id = ctx.user.id
    rev.effective_date = today
    if current is not None:
        rev.supersedes_id = current.id
    doc_before = snapshot(doc, DOC_FIELDS)
    doc.status = DocumentStatus.EFFECTIVE
    doc.next_review_date = clock.add_months_clamped(today, doc.review_interval_months)
    bump(doc)
    audit(
        ctx,
        "publication",
        "document",
        doc,
        before=doc_before,
        after=snapshot(doc, DOC_FIELDS),
        note=f"Revision {rev.version_label} effective {today.isoformat()}",
    )
    notify(
        ctx.db,
        ctx.ws_id,
        {doc.owner_id, rev.editor_id},
        event_type="publication",
        title=f"{doc.code} revision {rev.version_label} is now effective",
        resource_type="document",
        resource_id=doc.id,
        link=f"/app/documents/{doc.id}",
        priority=Priority.MEDIUM,
        exclude=ctx.user.id,
    )


def transition_document(ctx: Ctx, document_id: uuid.UUID, data: DocumentTransition) -> Document:
    doc = get_document(ctx, document_id, lock=True)
    check_version(doc, data.expected_version)
    t = data.transition
    before = snapshot(doc, DOC_FIELDS)
    if t == "archive":
        access.require(ctx, "documents.archive")
        if doc.status == DocumentStatus.ARCHIVED:
            raise invalid_transition(doc.status, t)
        reason = require_text(data.reason, "reason", "Archive reason")
        for rev in ctx.db.scalars(
            select(DocumentRevision).where(DocumentRevision.document_id == doc.id).with_for_update()
        ):
            if rev.status == RevisionStatus.EFFECTIVE:
                rev.status = RevisionStatus.ARCHIVED
                bump(rev)
            elif rev.status in REVISION_OPEN:
                reviews.cancel_open_reviews_for_revision(ctx, rev.id, f"Document archived: {reason}")
                rev.status = RevisionStatus.WITHDRAWN
                rev.withdrawn_reason = f"Document archived: {reason}"
                bump(rev)
        doc.status = DocumentStatus.ARCHIVED
        doc.archive_reason = reason
    else:
        raise invalid_transition(doc.status, t)
    bump(doc)
    audit(ctx, f"transition:{t}", "document", doc, before=before, after=snapshot(doc, DOC_FIELDS), note=data.reason)
    ctx.db.flush()
    return doc


def revision_by_number(ctx: Ctx, doc: Document, number: int) -> DocumentRevision:
    rev = ctx.db.scalar(
        select(DocumentRevision).where(
            DocumentRevision.document_id == doc.id, DocumentRevision.revision_number == number
        )
    )
    if rev is None:
        raise NotFound(f"Revision {number} not found")
    access.ensure_visible(ctx, DocumentRevision, rev.id)
    return rev


def line_diff(old: str, new: str) -> list[dict]:
    """Line-based diff with old/new line numbers for side-by-side or unified display."""
    a, b = old.splitlines(), new.splitlines()
    out: list[dict] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out.append({"kind": "equal", "old_number": i1 + k + 1, "new_number": j1 + k + 1, "text": a[i1 + k]})
            continue
        if tag in ("replace", "delete"):
            for k in range(i1, i2):
                out.append({"kind": "delete", "old_number": k + 1, "new_number": None, "text": a[k]})
        if tag in ("replace", "insert"):
            for k in range(j1, j2):
                out.append({"kind": "insert", "old_number": None, "new_number": k + 1, "text": b[k]})
    return out


def create_revision_for_change(
    ctx: Ctx, doc: Document, change_code: str, change_id: uuid.UUID
) -> DocumentRevision | None:
    """Used by change management: create a linked draft revision (never auto-published)."""
    if doc.status == DocumentStatus.ARCHIVED:
        return None
    existing = open_revision(ctx, doc.id)
    if existing is not None:
        if existing.change_request_id is None:
            existing.change_request_id = change_id
            bump(existing)
        return existing
    return _new_revision(ctx, doc, f"Revision required by change {change_code}", None, change_request_id=change_id)


def document_editors(ctx: Ctx, doc: Document) -> list[User]:
    return list(ctx.db.scalars(select(User).where(User.id == doc.owner_id)))
