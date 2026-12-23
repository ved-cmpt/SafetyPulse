"""Authorization: default deny. Every query is filtered by workspace and department scope.

Visibility rules return SQL WHERE clauses so that lists, search, exports and detail lookups
share one definition. Hidden records produce 404 rather than revealing existence.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ColumnElement, and_, exists, false, or_, select, true

from app.core.errors import Forbidden, NotFound
from app.models import (
    Action,
    ChangeRequest,
    Committee,
    CommitteeMember,
    Document,
    DocumentRevision,
    ExternalReference,
    Improvement,
    ImprovementCase,
    Meeting,
    Obligation,
    ObligationOccurrence,
    Program,
    ReviewAssignment,
    ReviewRequest,
)
from app.models.enums import (
    DocumentStatus,
    ProgramStatus,
    RevisionStatus,
    Role,
)
from app.services.context import Ctx

R = Role
MANAGERS = {R.HSE_MANAGER}
COORDINATION = {R.HSE_COORDINATOR, R.HSE_MANAGER}
CONTRIBUTORS = {R.PROGRAM_OWNER, R.HSE_COORDINATOR, R.HSE_MANAGER}
INTERNAL_READERS = {R.PROGRAM_OWNER, R.HSE_COORDINATOR, R.HSE_MANAGER, R.DEMO_ADMIN}

# Capability map shared with the frontend through GET /me (UI hides controls the server forbids).
CAPABILITIES: dict[str, set[Role]] = {
    "dashboard.view": set(Role),
    "programs.view": set(Role),
    "programs.create": CONTRIBUTORS,
    "programs.activate": MANAGERS,
    "programs.archive": MANAGERS,
    "programs.review": COORDINATION,
    "obligations.view": INTERNAL_READERS,
    "obligations.create": CONTRIBUTORS,
    "obligations.manage": COORDINATION,
    "evidence.submit": CONTRIBUTORS,
    "evidence.review": COORDINATION,
    "occurrences.waive": MANAGERS,
    "documents.view": set(Role),
    "documents.create": CONTRIBUTORS,
    "documents.publish": COORDINATION,
    "documents.archive": MANAGERS,
    "reviews.view": {R.PROGRAM_OWNER, R.HSE_COORDINATOR, R.HSE_MANAGER, R.STAKEHOLDER_REVIEWER, R.DEMO_ADMIN},
    "reviews.request": CONTRIBUTORS,
    "reviews.decide": {R.STAKEHOLDER_REVIEWER, R.HSE_COORDINATOR, R.HSE_MANAGER, R.PROGRAM_OWNER},
    "committees.view": {R.PROGRAM_OWNER, R.HSE_COORDINATOR, R.HSE_MANAGER, R.STAKEHOLDER_REVIEWER, R.DEMO_ADMIN},
    "committees.manage": COORDINATION,
    "meetings.manage": COORDINATION | {R.PROGRAM_OWNER},
    "meetings.finalize": COORDINATION,
    "actions.view": {R.PROGRAM_OWNER, R.HSE_COORDINATOR, R.HSE_MANAGER, R.STAKEHOLDER_REVIEWER, R.DEMO_ADMIN},
    "actions.create": CONTRIBUTORS,
    "actions.verify": COORDINATION,
    "actions.cancel": MANAGERS,
    "changes.view": INTERNAL_READERS,
    "changes.create": CONTRIBUTORS,
    "changes.assess": COORDINATION,
    "changes.decide": MANAGERS,
    "changes.close": MANAGERS,
    "improvements.view": INTERNAL_READERS,
    "improvements.create": CONTRIBUTORS,
    "improvements.approve": MANAGERS,
    "reports.view": INTERNAL_READERS,
    "exports.workbook": CONTRIBUTORS | {R.DEMO_ADMIN},
    "audit.search": MANAGERS,
    "admin.manage": {R.DEMO_ADMIN},
}


def capabilities_for(role: Role) -> list[str]:
    return sorted(k for k, roles in CAPABILITIES.items() if role in roles)


def require(ctx: Ctx, capability: str) -> None:
    if ctx.role not in CAPABILITIES[capability]:
        raise Forbidden(f"Your current role ({ctx.role.value}) cannot perform '{capability}'.")


def can(ctx: Ctx, capability: str) -> bool:
    return ctx.role in CAPABILITIES[capability]


def require_scope(ctx: Ctx, department_id: uuid.UUID | None) -> None:
    if not ctx.in_scope(department_id):
        raise Forbidden("That department is outside your assigned scope.")


def require_independent(actor_id: uuid.UUID, *others: uuid.UUID | None, what: str = "approve") -> None:
    if actor_id in {o for o in others if o is not None}:
        raise Forbidden(
            f"Independent review required: you cannot {what} a record you authored, submitted or own.",
            code="self_approval_forbidden",
        )


def ensure_visible(ctx: Ctx, model: Any, record_id: uuid.UUID) -> None:
    clause = visible(ctx, model)
    found = ctx.db.scalar(select(model.id).where(model.id == record_id, model.workspace_id == ctx.ws_id, clause))
    if found is None:
        raise NotFound(f"{model.__name__} not found")


def _dept(ctx: Ctx, column: Any) -> ColumnElement[bool]:
    if not ctx.scope:
        return false()
    return column.in_(ctx.scope)


def visible(ctx: Ctx, model: Any) -> ColumnElement[bool]:
    """WHERE clause selecting the records of ``model`` the current persona may see."""
    role = ctx.role
    uid = ctx.user.id
    if model is Program:
        clause = _dept(ctx, Program.department_id)
        if role in (R.VIEWER, R.STAKEHOLDER_REVIEWER):
            clause = and_(clause, Program.status != ProgramStatus.DRAFT)
        return clause
    if model in (Obligation, ObligationOccurrence):
        if role not in INTERNAL_READERS:
            return false()
        return _dept(ctx, model.department_id)
    if model is Document:
        clause = _dept(ctx, Document.department_id)
        if role in (R.VIEWER, R.STAKEHOLDER_REVIEWER):
            clause = and_(clause, Document.status != DocumentStatus.DRAFT)
        return clause
    if model is DocumentRevision:
        doc_ok = exists().where(Document.id == DocumentRevision.document_id, _dept(ctx, Document.department_id))
        if role in (R.VIEWER, R.STAKEHOLDER_REVIEWER):
            published = DocumentRevision.status.in_([RevisionStatus.EFFECTIVE, RevisionStatus.SUPERSEDED])
            if role is R.STAKEHOLDER_REVIEWER:
                assigned = exists().where(
                    ReviewRequest.document_revision_id == DocumentRevision.id,
                    ReviewAssignment.review_id == ReviewRequest.id,
                    ReviewAssignment.reviewer_id == uid,
                )
                return and_(doc_ok, or_(published, assigned))
            return and_(doc_ok, published)
        return doc_ok
    if model is ReviewRequest:
        assigned = exists().where(ReviewAssignment.review_id == ReviewRequest.id, ReviewAssignment.reviewer_id == uid)
        if role is R.STAKEHOLDER_REVIEWER:
            return assigned
        if role is R.VIEWER:
            return false()
        return or_(_dept(ctx, ReviewRequest.department_id), assigned, ReviewRequest.requester_id == uid)
    if model is Committee:
        if role is R.VIEWER:
            return false()
        member = exists().where(CommitteeMember.committee_id == Committee.id, CommitteeMember.user_id == uid)
        if role is R.STAKEHOLDER_REVIEWER:
            return member
        return or_(_dept(ctx, Committee.department_id), member)
    if model is Meeting:
        if role is R.VIEWER:
            return false()
        member = exists().where(CommitteeMember.committee_id == Meeting.committee_id, CommitteeMember.user_id == uid)
        if role is R.STAKEHOLDER_REVIEWER:
            return member
        return or_(_dept(ctx, Meeting.department_id), member)
    if model is Action:
        if role is R.VIEWER:
            return false()
        mine = or_(Action.assignee_id == uid, Action.verifier_id == uid)
        if role is R.STAKEHOLDER_REVIEWER:
            return mine
        return or_(_dept(ctx, Action.department_id), mine)
    if model is ChangeRequest:
        if role not in INTERNAL_READERS:
            return false()
        return _dept(ctx, ChangeRequest.department_id)
    if model is Improvement:
        if role not in INTERNAL_READERS:
            return false()
        return _dept(ctx, Improvement.department_id)
    if model is ExternalReference:
        # The note is an unreviewed source record, so it stays with internal readers.
        if role not in INTERNAL_READERS:
            return false()
        return _dept(ctx, ExternalReference.department_id)
    if model is ImprovementCase:
        # Everyone in scope can open the case; each linked record is then checked on its own.
        return _dept(ctx, ImprovementCase.department_id)
    return false()


def scoped(ctx: Ctx, model: Any) -> ColumnElement[bool]:
    """Workspace + visibility filter."""
    return and_(model.workspace_id == ctx.ws_id, visible(ctx, model))


def always() -> ColumnElement[bool]:
    return true()
