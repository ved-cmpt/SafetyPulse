"""Documented improvement cases, the review queue, revision feedback and draft communications."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Query, status

from app.api.deps import CtxDep
from app.api.routes.system import _check_filter_scope, _filters
from app.models import DocumentRevision, RevisionFeedback
from app.models.enums import CommunicationAudience
from app.schemas.cases import (
    CaseOut,
    CaseSummary,
    CommunicationIn,
    CommunicationOut,
    FeedbackIn,
    FeedbackOut,
    FeedbackResponseIn,
    ReviewQueue,
)
from app.schemas.common import UserRef
from app.schemas.work import CalculatedMeasurementIn, ImprovementDetail
from app.services import access, cases, feedback
from app.services import improvements as improvement_service

router = APIRouter(tags=["cases & review queue"])


def _feedback_out(ctx, rows: list[RevisionFeedback]) -> list[FeedbackOut]:
    labels: dict[uuid.UUID, str] = {}
    for r in rows:
        for rid in (r.revision_id, r.resolved_revision_id):
            if rid and rid not in labels:
                rev = ctx.db.get(DocumentRevision, rid)
                labels[rid] = rev.version_label if rev else ""
    return [
        FeedbackOut(
            id=r.id,
            revision_id=r.revision_id,
            revision_label=labels[r.revision_id],
            reviewer=UserRef.model_validate(r.reviewer),
            reviewer_role=r.reviewer_role,
            comment=r.comment,
            response=r.response,
            disposition=r.disposition,
            resulting_section=r.resulting_section,
            resolved_revision_id=r.resolved_revision_id,
            resolved_revision_label=labels.get(r.resolved_revision_id) if r.resolved_revision_id else None,
            responded_by=UserRef.model_validate(r.responded_by) if r.responded_by else None,
            responded_at=r.responded_at,
            created_at=r.created_at,
            version=r.version,
        )
        for r in rows
    ]


@router.get("/cases", response_model=list[CaseOut])
def list_cases(ctx: CtxDep):
    return cases.list_cases(ctx)


@router.get("/cases/{case_id}", response_model=CaseSummary)
def get_case(ctx: CtxDep, case_id: uuid.UUID):
    return cases.summary(ctx, cases.get_case(ctx, case_id=case_id))


@router.get("/programs/{program_id}/case-summary", response_model=CaseSummary)
def program_case_summary(ctx: CtxDep, program_id: uuid.UUID):
    return cases.summary(ctx, cases.get_case(ctx, program_id=program_id))


@router.get("/review-queue", response_model=ReviewQueue)
def review_queue(
    ctx: CtxDep,
    flag: Literal["open", "overdue", "returned", "missing_documentation", "reopened"] | None = Query(default=None),
    department_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
):
    f = _filters(department_id, program_id, owner_id, None, None)
    _check_filter_scope(ctx, f)
    return cases.queue(ctx, f, flag)


@router.get("/documents/{document_id}/feedback", response_model=list[FeedbackOut])
def list_feedback(ctx: CtxDep, document_id: uuid.UUID):
    return _feedback_out(ctx, feedback.list_feedback(ctx, document_id))


@router.post(
    "/document-revisions/{revision_id}/feedback", response_model=FeedbackOut, status_code=status.HTTP_201_CREATED
)
def add_feedback(ctx: CtxDep, revision_id: uuid.UUID, data: FeedbackIn):
    row = feedback.create_feedback(ctx, revision_id, data.comment)
    ctx.db.refresh(row)
    return _feedback_out(ctx, [row])[0]


@router.patch("/feedback/{feedback_id}", response_model=FeedbackOut)
def respond_to_feedback(ctx: CtxDep, feedback_id: uuid.UUID, data: FeedbackResponseIn):
    row = feedback.respond(ctx, feedback_id, **data.model_dump())
    return _feedback_out(ctx, [row])[0]


@router.get("/changes/{change_id}/communications", response_model=list[CommunicationOut])
def list_communications(ctx: CtxDep, change_id: uuid.UUID):
    return feedback.list_communications(ctx, change_id)


@router.put("/changes/{change_id}/communications/{audience}", response_model=CommunicationOut)
def save_communication(ctx: CtxDep, change_id: uuid.UUID, audience: CommunicationAudience, data: CommunicationIn):
    """Drafts only. Nothing is sent."""
    return feedback.save_communication(ctx, change_id, audience, **data.model_dump())


@router.post(
    "/improvements/{improvement_id}/measurements/calculated",
    response_model=ImprovementDetail,
    status_code=status.HTTP_201_CREATED,
)
def add_calculated_measurement(ctx: CtxDep, improvement_id: uuid.UUID, data: CalculatedMeasurementIn):
    from app.api.routes.work import _improvement_detail

    access.require(ctx, "improvements.view")
    improvement_service.add_calculated_measurement(ctx, improvement_id, data)
    ctx.db.expire_all()
    return _improvement_detail(ctx, improvement_service.get_improvement(ctx, improvement_id))
