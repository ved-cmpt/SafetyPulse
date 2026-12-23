"""Internal (fictional) obligations, due occurrences, evidence review and recurrence.

Occurrence lifecycle: not_started -> in_progress -> evidence_submitted -> accepted | returned;
returned -> evidence_submitted. waived/canceled require an HSE manager and a reason and are
never counted as accepted. Overdue is derived: due_date < local today and not terminal.

Recurrence: occurrence k is due on add_months_clamped(first_due_date, k * interval). Each due
date is computed from the original anchor (no month-end drift) and is unique per obligation.
The scheduler keeps generating the next occurrence while its due date falls within the
generation horizon (RECURRENCE_HORIZON_DAYS from local today). One-time obligations only have k=0.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, ValidationFailed, invalid_transition
from app.models import EvidenceSubmission, Obligation, ObligationOccurrence, Workspace
from app.models.enums import (
    OCCURRENCE_TERMINAL,
    EvidenceDecision,
    OccurrenceStatus,
    ProgramStatus,
    Recurrence,
    Role,
)
from app.schemas.programs import EvidenceIn, ObligationCreate, ObligationUpdate, OccurrenceTransition
from app.services import access
from app.services.context import Ctx, bump, check_version, consume_record_quota, get_or_404
from app.services.records import audit, next_code, notify, snapshot
from app.services.refs import program_ref, require_text, user_ref

INTERVALS = {Recurrence.MONTHLY: 1, Recurrence.QUARTERLY: 3, Recurrence.ANNUAL: 12}
OBL_FIELDS = ["title", "owner_id", "reviewer_id", "priority", "is_active", "recurrence", "first_due_date"]
OCC_FIELDS = ["status", "due_date", "reviewer_id", "accepted_at", "closed_reason"]
REVIEWER_ROLES = [Role.HSE_COORDINATOR, Role.HSE_MANAGER]
OWNER_ROLES = [Role.PROGRAM_OWNER, Role.HSE_COORDINATOR, Role.HSE_MANAGER]


def interval_months(obligation: Obligation) -> int | None:
    if obligation.recurrence == Recurrence.ONE_TIME:
        return None
    if obligation.recurrence == Recurrence.CUSTOM:
        return obligation.custom_interval_months
    return INTERVALS[obligation.recurrence]


def due_date_for(obligation: Obligation, sequence: int) -> date:
    months = interval_months(obligation)
    if months is None:
        if sequence != 0:
            raise ValueError("one-time obligations have a single occurrence")
        return obligation.first_due_date
    return clock.add_months_clamped(obligation.first_due_date, sequence * months)


def _insert_occurrence(db: Session, obligation: Obligation, sequence: int, due: date) -> bool:
    """Idempotent insert keyed on (obligation_id, sequence) / (obligation_id, due_date)."""
    exists = db.scalar(
        select(ObligationOccurrence.id).where(
            ObligationOccurrence.obligation_id == obligation.id,
            (ObligationOccurrence.sequence == sequence) | (ObligationOccurrence.due_date == due),
        )
    )
    if exists:
        return False
    code = f"{obligation.code}-{due.strftime('%y%m%d')}"
    result = db.execute(
        pg_insert(ObligationOccurrence)
        .values(
            id=uuid.uuid4(),
            workspace_id=obligation.workspace_id,
            obligation_id=obligation.id,
            code=code,
            sequence=sequence,
            due_date=due,
            status=OccurrenceStatus.NOT_STARTED,
            department_id=obligation.department_id,
            program_id=obligation.program_id,
            reviewer_id=obligation.reviewer_id,
            version=1,
        )
        .on_conflict_do_nothing()
        .returning(ObligationOccurrence.id)
    )
    return result.first() is not None


def generate_occurrences(db: Session, obligation: Obligation, horizon_end: date) -> int:
    """Create missing occurrences up to horizon_end. Always ensures occurrence 0 exists."""
    created = 0
    latest = db.scalar(
        select(func.max(ObligationOccurrence.sequence)).where(ObligationOccurrence.obligation_id == obligation.id)
    )
    if latest is None:
        created += int(_insert_occurrence(db, obligation, 0, obligation.first_due_date))
        latest = 0
    if not obligation.is_active or interval_months(obligation) is None:
        return created
    seq = latest + 1
    # bounded loop: at most 400 iterations (e.g. monthly for 33 years) to avoid runaway generation
    for _ in range(400):
        due = due_date_for(obligation, seq)
        if due > horizon_end:
            break
        created += int(_insert_occurrence(db, obligation, seq, due))
        seq += 1
    return created


def run_recurrence(db: Session, workspace: Workspace, horizon_days: int | None = None) -> int:
    horizon = horizon_days if horizon_days is not None else get_settings().recurrence_horizon_days
    horizon_end = clock.local_today(workspace.timezone) + timedelta(days=horizon)
    created = 0
    obligations = db.scalars(
        select(Obligation).where(Obligation.workspace_id == workspace.id, Obligation.is_active.is_(True))
    ).all()
    for obligation in obligations:
        # serialize generation per obligation across workers
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"recur:{obligation.id}"})
        created += generate_occurrences(db, obligation, horizon_end)
    return created


# ---------------------------------------------------------------------------------------
def get_obligation(ctx: Ctx, obligation_id: uuid.UUID, *, lock: bool = False) -> Obligation:
    access.ensure_visible(ctx, Obligation, obligation_id)
    return get_or_404(ctx, Obligation, obligation_id, lock=lock)


def get_occurrence(ctx: Ctx, occurrence_id: uuid.UUID, *, lock: bool = False) -> ObligationOccurrence:
    access.ensure_visible(ctx, ObligationOccurrence, occurrence_id)
    return get_or_404(ctx, ObligationOccurrence, occurrence_id, lock=lock)


def create_obligation(ctx: Ctx, data: ObligationCreate) -> Obligation:
    access.require(ctx, "obligations.create")
    program = program_ref(ctx, data.program_id)
    assert program is not None
    if program.status == ProgramStatus.ARCHIVED:
        raise ValidationFailed("Program is archived", field_errors={"program_id": "Program is archived"})
    if ctx.role == Role.PROGRAM_OWNER and program.owner_id != ctx.user.id:
        raise Forbidden("Program owners can only add obligations to programs they own.")
    user_ref(ctx, data.owner_id, "owner_id", roles=OWNER_ROLES, department_id=program.department_id)
    user_ref(ctx, data.reviewer_id, "reviewer_id", roles=REVIEWER_ROLES)
    if data.owner_id == data.reviewer_id:
        raise ValidationFailed(
            "The evidence reviewer must be independent of the obligation owner",
            field_errors={"reviewer_id": "Choose a different person from the owner"},
        )
    if (data.recurrence == Recurrence.CUSTOM) != (data.custom_interval_months is not None):
        raise ValidationFailed(
            "custom_interval_months is required only for custom recurrence",
            field_errors={"custom_interval_months": "Required for custom recurrence only"},
        )
    consume_record_quota(ctx)
    obligation = Obligation(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "OBL"),
        program_id=program.id,
        title=data.title,
        description=data.description,
        source_type=data.source_type,
        source_reference=data.source_reference,
        owner_id=data.owner_id,
        reviewer_id=data.reviewer_id,
        department_id=program.department_id,
        recurrence=data.recurrence,
        custom_interval_months=data.custom_interval_months,
        first_due_date=data.first_due_date,
        required_evidence=data.required_evidence,
        priority=data.priority,
        created_by_id=ctx.user.id,
        is_active=True,
    )
    ctx.db.add(obligation)
    ctx.db.flush()
    horizon_end = ctx.today() + timedelta(days=get_settings().recurrence_horizon_days)
    generate_occurrences(ctx.db, obligation, horizon_end)
    audit(ctx, "create", "obligation", obligation, after=snapshot(obligation, OBL_FIELDS))
    notify(
        ctx.db,
        ctx.ws_id,
        {obligation.owner_id},
        event_type="assignment",
        title=f"You own obligation {obligation.code}: {obligation.title}",
        resource_type="obligation",
        resource_id=obligation.id,
        link=f"/app/obligations/{obligation.id}",
        exclude=ctx.user.id,
    )
    ctx.db.flush()
    ctx.db.refresh(obligation)
    return obligation


def update_obligation(ctx: Ctx, obligation_id: uuid.UUID, data: ObligationUpdate) -> Obligation:
    obligation = get_obligation(ctx, obligation_id, lock=True)
    access.require(ctx, "obligations.manage")
    check_version(obligation, data.expected_version)
    before = snapshot(obligation, OBL_FIELDS)
    fields = data.model_dump(exclude_unset=True, exclude={"expected_version"})
    owner_id = fields.get("owner_id", obligation.owner_id)
    reviewer_id = fields.get("reviewer_id", obligation.reviewer_id)
    if "owner_id" in fields:
        user_ref(ctx, owner_id, "owner_id", roles=OWNER_ROLES, department_id=obligation.department_id)
    if "reviewer_id" in fields:
        user_ref(ctx, reviewer_id, "reviewer_id", roles=REVIEWER_ROLES)
    if owner_id == reviewer_id:
        raise ValidationFailed(
            "The evidence reviewer must be independent of the obligation owner",
            field_errors={"reviewer_id": "Choose a different person from the owner"},
        )
    for key, value in fields.items():
        setattr(obligation, key, value)
    if "reviewer_id" in fields:
        # open occurrences follow the new reviewer; decided history is preserved
        for occ in ctx.db.scalars(
            select(ObligationOccurrence).where(
                ObligationOccurrence.obligation_id == obligation.id,
                ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL)),
            )
        ):
            occ.reviewer_id = reviewer_id
            bump(occ)
    bump(obligation)
    after = snapshot(obligation, OBL_FIELDS)
    changed = {k: v for k, v in after.items() if before.get(k) != v}
    action = "assignment_change" if {"owner_id", "reviewer_id"} & changed.keys() else "update"
    audit(ctx, action, "obligation", obligation, before={k: before[k] for k in changed}, after=changed)
    ctx.db.flush()
    ctx.db.refresh(obligation)
    return obligation


def _occ_link(occ: ObligationOccurrence) -> str:
    return f"/app/occurrences/{occ.id}"


def submit_evidence(ctx: Ctx, occurrence_id: uuid.UUID, data: EvidenceIn) -> ObligationOccurrence:
    occ = get_occurrence(ctx, occurrence_id, lock=True)
    access.require(ctx, "evidence.submit")
    check_version(occ, data.expected_version)
    obligation = occ.obligation
    if ctx.role == Role.PROGRAM_OWNER and ctx.user.id != obligation.owner_id:
        raise Forbidden("Only the obligation owner or HSE coordination can submit evidence.")
    if occ.status not in (OccurrenceStatus.NOT_STARTED, OccurrenceStatus.IN_PROGRESS, OccurrenceStatus.RETURNED):
        raise invalid_transition(occ.status, "submit_evidence")
    if ctx.user.id == occ.reviewer_id:
        raise Forbidden(
            "You are the assigned evidence reviewer for this occurrence and cannot also submit its evidence.",
            code="self_approval_forbidden",
        )
    consume_record_quota(ctx)
    before = snapshot(occ, OCC_FIELDS)
    evidence = EvidenceSubmission(
        workspace_id=ctx.ws_id,
        occurrence_id=occ.id,
        summary=data.summary,
        reference=data.reference,
        notes=data.notes,
        submitted_by_id=ctx.user.id,
        submitted_at=ctx.now(),
        decision=EvidenceDecision.PENDING,
    )
    ctx.db.add(evidence)
    occ.status = OccurrenceStatus.EVIDENCE_SUBMITTED
    bump(occ)
    ctx.db.flush()
    audit(ctx, "evidence_submitted", "obligation_occurrence", occ, before=before, after=snapshot(occ, OCC_FIELDS))
    notify(
        ctx.db,
        ctx.ws_id,
        {occ.reviewer_id},
        event_type="verification_request",
        title=f"Evidence submitted for {occ.code}: {obligation.title}",
        resource_type="obligation_occurrence",
        resource_id=occ.id,
        link=_occ_link(occ),
        exclude=ctx.user.id,
    )
    return occ


def _pending_evidence(ctx: Ctx, occ: ObligationOccurrence) -> EvidenceSubmission:
    ev = ctx.db.scalar(
        select(EvidenceSubmission)
        .where(
            EvidenceSubmission.occurrence_id == occ.id,
            EvidenceSubmission.decision == EvidenceDecision.PENDING,
        )
        .order_by(EvidenceSubmission.submitted_at.desc())
        .with_for_update()
    )
    if ev is None:
        raise Conflict("No pending evidence submission to review.", code="invalid_transition")
    return ev


def transition_occurrence(ctx: Ctx, occurrence_id: uuid.UUID, data: OccurrenceTransition) -> ObligationOccurrence:
    occ = get_occurrence(ctx, occurrence_id, lock=True)
    check_version(occ, data.expected_version)
    t = data.transition
    before = snapshot(occ, OCC_FIELDS)
    obligation = occ.obligation
    now = ctx.now()

    if t == "start":
        if occ.status != OccurrenceStatus.NOT_STARTED:
            raise invalid_transition(occ.status, t)
        access.require(ctx, "evidence.submit")
        if ctx.role == Role.PROGRAM_OWNER and ctx.user.id != obligation.owner_id:
            raise Forbidden("Only the obligation owner or HSE coordination can start this item.")
        occ.status = OccurrenceStatus.IN_PROGRESS
    elif t in ("accept", "return"):
        if occ.status != OccurrenceStatus.EVIDENCE_SUBMITTED:
            raise invalid_transition(occ.status, t)
        access.require(ctx, "evidence.review")
        if ctx.user.id != occ.reviewer_id and ctx.role != Role.HSE_MANAGER:
            raise Forbidden("Only the assigned reviewer (or an HSE manager) can decide on this evidence.")
        evidence = _pending_evidence(ctx, occ)
        access.require_independent(ctx.user.id, evidence.submitted_by_id, obligation.owner_id, what="review")
        evidence.decided_by_id = ctx.user.id
        evidence.decided_at = now
        if t == "accept":
            evidence.decision = EvidenceDecision.ACCEPTED
            evidence.decision_reason = data.reason
            occ.status = OccurrenceStatus.ACCEPTED
            occ.accepted_at = now
            occ.accepted_by_id = ctx.user.id
            event, title = "approval_granted", f"Evidence accepted for {occ.code}"
        else:
            reason = require_text(data.reason, "reason", "Return reason")
            evidence.decision = EvidenceDecision.RETURNED
            evidence.decision_reason = reason
            occ.status = OccurrenceStatus.RETURNED
            event, title = "changes_requested", f"Evidence returned for {occ.code}: {reason[:80]}"
        notify(
            ctx.db,
            ctx.ws_id,
            {evidence.submitted_by_id, obligation.owner_id},
            event_type=event,
            title=title,
            resource_type="obligation_occurrence",
            resource_id=occ.id,
            link=_occ_link(occ),
            exclude=ctx.user.id,
        )
    elif t in ("waive", "cancel"):
        if occ.status in OCCURRENCE_TERMINAL:
            raise invalid_transition(occ.status, t)
        access.require(ctx, "occurrences.waive")
        access.require_independent(ctx.user.id, obligation.owner_id, what=t)
        occ.closed_reason = require_text(data.reason, "reason", "Reason")
        occ.closed_by_id = ctx.user.id
        occ.status = OccurrenceStatus.WAIVED if t == "waive" else OccurrenceStatus.CANCELED
    else:
        raise invalid_transition(occ.status, t)

    bump(occ)
    action = {"accept": "approval", "return": "evidence_returned"}.get(t, f"transition:{t}")
    audit(
        ctx,
        action,
        "obligation_occurrence",
        occ,
        before=before,
        after=snapshot(occ, OCC_FIELDS),
        note=data.reason,
    )
    ctx.db.flush()
    return occ


def is_overdue(occ: ObligationOccurrence, today: date) -> bool:
    return occ.status not in OCCURRENCE_TERMINAL and occ.due_date < today


def accepted_on_time(occ: ObligationOccurrence, tz: str) -> bool | None:
    if occ.status != OccurrenceStatus.ACCEPTED or occ.accepted_at is None:
        return None
    return clock.local_date_of(occ.accepted_at, tz) <= occ.due_date
