from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import exists, func, or_, select

from app.api import serializers as S
from app.api.deps import CtxDep, PageDep
from app.api.routes.work import change_version_out
from app.core.errors import NotFound, ValidationFailed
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
    AssignmentKind,
    DocumentStatus,
    DocumentType,
    ReviewStatus,
    ReviewTargetType,
    RevisionStatus,
)
from app.schemas.common import Page
from app.schemas.documents import (
    CommentOut,
    DiffLine,
    DiffOut,
    DocumentCreate,
    DocumentDetail,
    DocumentOut,
    DocumentTransition,
    ReviewCommentIn,
    ReviewCreate,
    ReviewDecisionIn,
    ReviewDetail,
    ReviewOut,
    ReviewTarget,
    ReviewTransition,
    RevisionCreate,
    RevisionOut,
    RevisionSummary,
    RevisionTransition,
    RevisionUpdate,
)
from app.services import access, reviews
from app.services import documents as doc_service

router = APIRouter(tags=["documents & reviews"])


def _like(q: str) -> str:
    return f"%{q.strip().replace('%', r'\%').replace('_', r'\_')}%"


def _detail(ctx, doc: Document) -> DocumentDetail:
    doc = S.fresh(ctx, doc)
    base = S.documents_out(ctx, [doc])[0]
    revs = ctx.db.scalars(
        select(DocumentRevision)
        .where(DocumentRevision.document_id == doc.id, access.visible(ctx, DocumentRevision))
        .order_by(DocumentRevision.revision_number.desc())
    ).all()
    return DocumentDetail(**base.model_dump(), revisions=[RevisionSummary.model_validate(r) for r in revs])


@router.get("/documents", response_model=Page[DocumentOut])
def list_documents(
    ctx: CtxDep,
    pg: PageDep,
    q: str | None = Query(default=None, max_length=100),
    status_: Annotated[DocumentStatus | None, Query(alias="status")] = None,
    doc_type: DocumentType | None = None,
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    review_due: int | None = Query(default=None, ge=0, le=365),
    revision_status: RevisionStatus | None = None,
):
    stmt = select(Document).where(access.scoped(ctx, Document))
    if q:
        stmt = stmt.where(or_(Document.title.ilike(_like(q)), Document.code.ilike(_like(q))))
    for col, val in (
        (Document.status, status_),
        (Document.doc_type, doc_type),
        (Document.department_id, department_id),
        (Document.program_id, program_id),
        (Document.owner_id, owner_id),
    ):
        if val is not None:
            stmt = stmt.where(col == val)
    if review_due is not None:
        stmt = stmt.where(
            Document.status == DocumentStatus.EFFECTIVE,
            Document.next_review_date <= ctx.today() + timedelta(days=review_due),
        )
    if revision_status is not None:
        stmt = stmt.where(
            exists().where(
                DocumentRevision.document_id == Document.id,
                DocumentRevision.status == revision_status,
                access.visible(ctx, DocumentRevision),
            )
        )
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(stmt.order_by(Document.code, Document.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page(items=S.documents_out(ctx, rows), total=total, page=pg.page, page_size=pg.page_size)


@router.post("/documents", response_model=DocumentDetail, status_code=status.HTTP_201_CREATED)
def create_document(ctx: CtxDep, data: DocumentCreate):
    return _detail(ctx, doc_service.create_document(ctx, data))


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(ctx: CtxDep, document_id: uuid.UUID):
    return _detail(ctx, doc_service.get_document(ctx, document_id))


@router.post("/documents/{document_id}/transitions", response_model=DocumentDetail)
def transition_document(ctx: CtxDep, document_id: uuid.UUID, data: DocumentTransition):
    return _detail(ctx, doc_service.transition_document(ctx, document_id, data))


@router.get("/documents/{document_id}/revisions", response_model=list[RevisionSummary])
def list_revisions(ctx: CtxDep, document_id: uuid.UUID):
    doc = doc_service.get_document(ctx, document_id)
    return _detail(ctx, doc).revisions


@router.post("/documents/{document_id}/revisions", response_model=RevisionOut, status_code=status.HTTP_201_CREATED)
def create_revision(ctx: CtxDep, document_id: uuid.UUID, data: RevisionCreate):
    return RevisionOut.model_validate(S.fresh(ctx, doc_service.create_revision(ctx, document_id, data)))


@router.get("/documents/{document_id}/versions/{revision_number}", response_model=RevisionOut)
def get_revision_by_number(ctx: CtxDep, document_id: uuid.UUID, revision_number: int):
    doc = doc_service.get_document(ctx, document_id)
    return RevisionOut.model_validate(doc_service.revision_by_number(ctx, doc, revision_number))


@router.get("/document-revisions/{revision_id}", response_model=RevisionOut)
def get_revision(ctx: CtxDep, revision_id: uuid.UUID):
    return RevisionOut.model_validate(doc_service.get_revision(ctx, revision_id))


@router.patch("/document-revisions/{revision_id}", response_model=RevisionOut)
def update_revision(ctx: CtxDep, revision_id: uuid.UUID, data: RevisionUpdate):
    """Draft-only edit. Published and submitted revisions are immutable."""
    return RevisionOut.model_validate(S.fresh(ctx, doc_service.update_revision(ctx, revision_id, data)))


@router.post("/document-revisions/{revision_id}/transitions", response_model=RevisionOut)
def transition_revision(ctx: CtxDep, revision_id: uuid.UUID, data: RevisionTransition):
    """Transitions: submit (creates a review round), publish, withdraw."""
    return RevisionOut.model_validate(S.fresh(ctx, doc_service.transition_revision(ctx, revision_id, data)))


@router.get("/documents/{document_id}/diff", response_model=DiffOut)
def diff(ctx: CtxDep, document_id: uuid.UUID, from_version: int = Query(ge=1), to_version: int = Query(ge=1)):
    doc = doc_service.get_document(ctx, document_id)
    a = doc_service.revision_by_number(ctx, doc, from_version)
    b = doc_service.revision_by_number(ctx, doc, to_version)
    lines = doc_service.line_diff(a.body_markdown, b.body_markdown)
    return DiffOut(
        document_id=doc.id,
        from_version=a.version_label,
        to_version=b.version_label,
        from_status=a.status,
        to_status=b.status,
        added=sum(1 for x in lines if x["kind"] == "insert"),
        removed=sum(1 for x in lines if x["kind"] == "delete"),
        lines=[DiffLine(**x) for x in lines],
    )


# ---- reviews ----------------------------------------------------------------------------------------
@router.get("/reviews", response_model=Page[ReviewOut])
def list_reviews(
    ctx: CtxDep,
    pg: PageDep,
    status_: Annotated[str | None, Query(alias="status", description="status value, open, or awaiting_me")] = None,
    target_type: ReviewTargetType | None = None,
    department_id: uuid.UUID | None = None,
    reviewer_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=100),
    due_from: date | None = None,
    due_to: date | None = None,
    document_id: uuid.UUID | None = None,
    change_id: uuid.UUID | None = None,
):
    access.require(ctx, "reviews.view")
    stmt = select(ReviewRequest).where(access.scoped(ctx, ReviewRequest))
    if status_ == "open":
        stmt = stmt.where(ReviewRequest.status.in_([ReviewStatus.REQUESTED, ReviewStatus.IN_REVIEW]))
    elif status_ == "awaiting_me":
        stmt = stmt.where(
            ReviewRequest.status.in_([ReviewStatus.REQUESTED, ReviewStatus.IN_REVIEW]),
            exists().where(
                ReviewAssignment.review_id == ReviewRequest.id,
                ReviewAssignment.reviewer_id == ctx.user.id,
                ReviewAssignment.kind != AssignmentKind.CONSULTED,
                ~exists().where(ReviewDecision.assignment_id == ReviewAssignment.id),
            ),
        )
    elif status_:
        try:
            stmt = stmt.where(ReviewRequest.status == ReviewStatus(status_))
        except ValueError as exc:
            raise ValidationFailed("Unknown status filter", field_errors={"status": "Unknown filter"}) from exc
    if target_type:
        stmt = stmt.where(ReviewRequest.target_type == target_type)
    if department_id:
        stmt = stmt.where(ReviewRequest.department_id == department_id)
    if reviewer_id:
        stmt = stmt.where(
            exists().where(ReviewAssignment.review_id == ReviewRequest.id, ReviewAssignment.reviewer_id == reviewer_id)
        )
    if q:
        stmt = stmt.where(or_(ReviewRequest.title.ilike(_like(q)), ReviewRequest.code.ilike(_like(q))))
    if due_from:
        stmt = stmt.where(ReviewRequest.due_date >= due_from)
    if due_to:
        stmt = stmt.where(ReviewRequest.due_date <= due_to)
    if document_id:
        stmt = stmt.where(
            exists().where(
                DocumentRevision.id == ReviewRequest.document_revision_id, DocumentRevision.document_id == document_id
            )
        )
    if change_id:
        stmt = stmt.where(
            exists().where(ChangeVersion.id == ReviewRequest.change_version_id, ChangeVersion.change_id == change_id)
        )
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = ctx.db.scalars(
        stmt.order_by(ReviewRequest.created_at.desc(), ReviewRequest.id).offset(pg.offset).limit(pg.page_size)
    ).all()
    return Page(items=[S.review_out(ctx, r) for r in rows], total=total, page=pg.page, page_size=pg.page_size)


def _review_detail(ctx, review: ReviewRequest) -> ReviewDetail:
    review = S.fresh(ctx, review)
    base = S.review_out(ctx, review)
    live_hash = reviews.current_target_hash(ctx, review)
    if review.target_type == ReviewTargetType.DOCUMENT_REVISION:
        rev = ctx.db.get(DocumentRevision, review.document_revision_id)
        doc = ctx.db.get(Document, rev.document_id)
        target = ReviewTarget(
            type=review.target_type,
            id=rev.id,
            label=f"{doc.code} revision {rev.version_label}",
            link=f"/app/documents/{doc.id}",
            record_code=doc.code,
            record_id=doc.id,
            current_hash=live_hash,
            is_stale=live_hash != review.target_content_hash,
        )
        prior = ctx.db.scalars(
            select(ReviewRequest)
            .where(ReviewRequest.document_revision_id == rev.id, ReviewRequest.id != review.id)
            .order_by(ReviewRequest.round_number.desc())
        ).all()
    else:
        ver = ctx.db.get(ChangeVersion, review.change_version_id)
        chg = ctx.db.get(ChangeRequest, ver.change_id)
        target = ReviewTarget(
            type=review.target_type,
            id=ver.id,
            label=f"{chg.code} proposal v{ver.version_number}",
            link=f"/app/changes/{chg.id}",
            record_code=chg.code,
            record_id=chg.id,
            current_hash=live_hash,
            is_stale=live_hash != review.target_content_hash,
        )
        prior = ctx.db.scalars(
            select(ReviewRequest)
            .join(ChangeVersion, ChangeVersion.id == ReviewRequest.change_version_id)
            .where(ChangeVersion.change_id == chg.id, ReviewRequest.id != review.id)
            .order_by(ReviewRequest.round_number.desc())
        ).all()
    comments = ctx.db.scalars(
        select(ReviewComment).where(ReviewComment.review_id == review.id).order_by(ReviewComment.created_at)
    ).all()
    detail = ReviewDetail(
        **base.model_dump(),
        target=target,
        comments=[CommentOut.model_validate(c) for c in comments],
        previous_rounds=[S.review_out(ctx, r) for r in prior],
    )
    # The target content is embedded so assigned reviewers can review without access to the source module.
    if review.target_type == ReviewTargetType.DOCUMENT_REVISION:
        detail.document_revision = RevisionOut.model_validate(rev)
        if rev.supersedes_id:
            prev = ctx.db.get(DocumentRevision, rev.supersedes_id)
            if prev is not None and prev.status in (RevisionStatus.EFFECTIVE, RevisionStatus.SUPERSEDED):
                detail.previous_effective = RevisionOut.model_validate(prev)
    else:
        detail.change_version = change_version_out(ctx, ver).model_dump(mode="json")
    return detail


@router.post("/reviews", response_model=ReviewDetail, status_code=status.HTTP_201_CREATED)
def create_review(ctx: CtxDep, data: ReviewCreate):
    """Submit a draft document revision for review (same rules as the revision 'submit' transition)."""
    if data.target_type != ReviewTargetType.DOCUMENT_REVISION:
        raise ValidationFailed(
            "Change proposals are sent for review with the change 'send_for_review' transition.",
            field_errors={"target_type": "Use /changes/{id}/transitions"},
        )
    rev = doc_service.transition_revision(
        ctx,
        data.target_id,
        RevisionTransition(
            transition="submit",
            reviewer_ids=data.reviewer_ids,
            consulted_ids=data.consulted_ids,
            final_approver_id=data.final_approver_id,
            due_date=data.due_date,
            message=data.message,
        ),
    )
    review = ctx.db.scalar(
        select(ReviewRequest)
        .where(ReviewRequest.document_revision_id == rev.id)
        .order_by(ReviewRequest.round_number.desc())
    )
    if review is None:
        raise NotFound("No review exists for this revision")
    return _review_detail(ctx, review)


@router.get("/reviews/{review_id}", response_model=ReviewDetail)
def get_review(ctx: CtxDep, review_id: uuid.UUID):
    return _review_detail(ctx, reviews.get_review(ctx, review_id))


@router.post("/reviews/{review_id}/decisions", response_model=ReviewDetail)
def decide(ctx: CtxDep, review_id: uuid.UUID, data: ReviewDecisionIn):
    review = reviews.decide(
        ctx,
        review_id,
        decision=data.decision,
        comment=data.comment,
        content_hash=data.content_hash,
        expected_version=data.expected_version,
    )
    return _review_detail(ctx, review)


@router.post("/reviews/{review_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def comment(ctx: CtxDep, review_id: uuid.UUID, data: ReviewCommentIn):
    return CommentOut.model_validate(reviews.add_comment(ctx, review_id, data.body))


@router.post("/reviews/{review_id}/transitions", response_model=ReviewDetail)
def transition_review(ctx: CtxDep, review_id: uuid.UUID, data: ReviewTransition):
    if data.transition != "cancel":
        raise ValidationFailed(
            "Only 'cancel' is a review transition; decisions use /decisions.",
            field_errors={"transition": "Unknown transition"},
        )
    return _review_detail(ctx, reviews.cancel_review(ctx, review_id, data.reason, data.expected_version))
