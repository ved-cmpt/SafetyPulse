"""HSE program register: lifecycle draft -> active -> under_review -> active / archived."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, update

from app.core.errors import Conflict, Forbidden, ValidationFailed, invalid_transition
from app.models import Action, Obligation, ObligationOccurrence, Program, ProgramObjective, ProgramReview
from app.models.enums import (
    ACTION_TERMINAL,
    OCCURRENCE_TERMINAL,
    ProgramReviewDecision,
    ProgramStatus,
    Role,
)
from app.schemas.programs import ProgramCreate, ProgramReviewIn, ProgramTransition, ProgramUpdate
from app.services import access
from app.services.context import Ctx, bump, check_version, consume_record_quota, get_or_404
from app.services.records import audit, next_code, notify, snapshot
from app.services.refs import department_ref, program_ref, require_text, user_ref

AUDIT_FIELDS = [
    "name",
    "category",
    "status",
    "owner_id",
    "sponsor_id",
    "department_id",
    "next_review_date",
    "review_frequency_months",
    "archive_reason",
]
OWNER_ROLES = [Role.PROGRAM_OWNER, Role.HSE_COORDINATOR, Role.HSE_MANAGER]


def get_program(ctx: Ctx, program_id: uuid.UUID, *, lock: bool = False) -> Program:
    access.ensure_visible(ctx, Program, program_id)
    return get_or_404(ctx, Program, program_id, lock=lock)


def _can_edit(ctx: Ctx, program: Program) -> bool:
    if ctx.role in (Role.HSE_COORDINATOR, Role.HSE_MANAGER):
        return True
    return ctx.role == Role.PROGRAM_OWNER and program.owner_id == ctx.user.id


def _replace_objectives(ctx: Ctx, program: Program, objectives: list) -> None:
    ctx.db.query(ProgramObjective).filter(ProgramObjective.program_id == program.id).delete()
    for i, obj in enumerate(objectives):
        ctx.db.add(
            ProgramObjective(
                workspace_id=ctx.ws_id,
                program_id=program.id,
                title=obj.title,
                measure=obj.measure,
                target=obj.target,
                sort_order=i,
            )
        )


def create_program(ctx: Ctx, data: ProgramCreate) -> Program:
    access.require(ctx, "programs.create")
    dept = department_ref(ctx, data.department_id)
    owner_id = data.owner_id
    if ctx.role == Role.PROGRAM_OWNER and owner_id is None:
        owner_id = ctx.user.id
    user_ref(ctx, owner_id, "owner_id", roles=OWNER_ROLES, required=False)
    user_ref(ctx, data.sponsor_id, "sponsor_id", roles=[Role.HSE_MANAGER], required=False)
    consume_record_quota(ctx)
    program = Program(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "PRG"),
        name=data.name,
        description=data.description,
        category=data.category,
        department_id=dept.id,
        owner_id=owner_id,
        sponsor_id=data.sponsor_id,
        created_by_id=ctx.user.id,
        start_date=data.start_date,
        review_frequency_months=data.review_frequency_months,
        next_review_date=data.next_review_date,
        success_measures=data.success_measures,
        status=ProgramStatus.DRAFT,
    )
    ctx.db.add(program)
    ctx.db.flush()
    _replace_objectives(ctx, program, data.objectives)
    audit(ctx, "create", "program", program, after=snapshot(program, AUDIT_FIELDS))
    ctx.db.flush()
    ctx.db.refresh(program)
    return program


def update_program(ctx: Ctx, program_id: uuid.UUID, data: ProgramUpdate) -> Program:
    program = get_program(ctx, program_id, lock=True)
    if not _can_edit(ctx, program):
        raise Forbidden("Only the program owner, an HSE coordinator or an HSE manager can edit this program.")
    if program.status == ProgramStatus.ARCHIVED:
        raise Conflict("Archived programs are read-only.", code="read_only")
    check_version(program, data.expected_version)
    before = snapshot(program, AUDIT_FIELDS)
    fields = data.model_dump(exclude_unset=True, exclude={"expected_version", "objectives"})
    if "owner_id" in fields:
        user_ref(ctx, fields["owner_id"], "owner_id", roles=OWNER_ROLES)
    if "sponsor_id" in fields:
        user_ref(ctx, fields["sponsor_id"], "sponsor_id", roles=[Role.HSE_MANAGER], required=False)
    for key, value in fields.items():
        setattr(program, key, value)
    if data.objectives is not None:
        _replace_objectives(ctx, program, data.objectives)
    bump(program)
    after = snapshot(program, AUDIT_FIELDS)
    changed = {k: v for k, v in after.items() if before.get(k) != v}
    action = "assignment_change" if "owner_id" in changed else "update"
    if "next_review_date" in changed:
        action = "due_date_change" if action == "update" else action
    audit(ctx, action, "program", program, before={k: before[k] for k in changed}, after=changed)
    ctx.db.flush()
    ctx.db.refresh(program)
    return program


def _open_dependents(ctx: Ctx, program_id: uuid.UUID) -> tuple[int, int]:
    open_occ = ctx.db.scalar(
        select(func.count())
        .select_from(ObligationOccurrence)
        .join(Obligation, Obligation.id == ObligationOccurrence.obligation_id)
        .where(
            ObligationOccurrence.program_id == program_id,
            Obligation.is_active.is_(True),
            ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL)),
        )
    )
    open_actions = ctx.db.scalar(
        select(func.count())
        .select_from(Action)
        .where(Action.program_id == program_id, Action.status.not_in(list(ACTION_TERMINAL)))
    )
    return int(open_occ or 0), int(open_actions or 0)


def transition_program(ctx: Ctx, program_id: uuid.UUID, data: ProgramTransition) -> Program:
    program = get_program(ctx, program_id, lock=True)
    check_version(program, data.expected_version)
    before = snapshot(program, AUDIT_FIELDS)
    t = data.transition
    now = ctx.now()
    link = f"/app/programs/{program.id}"

    if t == "request_activation":
        if program.status != ProgramStatus.DRAFT:
            raise invalid_transition(program.status, t)
        if not _can_edit(ctx, program):
            raise Forbidden("Only the owner or HSE coordination can request activation.")
        _activation_gate(program)
        program.activation_requested_at = now
        from app.models import User  # local import to avoid cycle

        managers = ctx.db.scalars(
            select(User.id).where(User.workspace_id == ctx.ws_id, User.role == Role.HSE_MANAGER)
        ).all()
        notify(
            ctx.db,
            ctx.ws_id,
            set(managers),
            event_type="approval_requested",
            title=f"Activation requested: {program.code} {program.name}",
            resource_type="program",
            resource_id=program.id,
            link=link,
            exclude=ctx.user.id,
        )
    elif t == "activate":
        if program.status != ProgramStatus.DRAFT:
            raise invalid_transition(program.status, t)
        access.require(ctx, "programs.activate")
        access.require_independent(ctx.user.id, program.owner_id, program.created_by_id, what="activate")
        _activation_gate(program)
        program.status = ProgramStatus.ACTIVE
        program.activated_by_id = ctx.user.id
        program.activated_at = now
        notify(
            ctx.db,
            ctx.ws_id,
            {program.owner_id},
            event_type="approval_granted",
            title=f"Program activated: {program.code}",
            resource_type="program",
            resource_id=program.id,
            link=link,
            exclude=ctx.user.id,
        )
    elif t == "start_review":
        if program.status != ProgramStatus.ACTIVE:
            raise invalid_transition(program.status, t)
        if not _can_edit(ctx, program):
            raise Forbidden("Only the owner or HSE coordination can start a program review.")
        program.status = ProgramStatus.UNDER_REVIEW
    elif t == "archive":
        if program.status not in (ProgramStatus.ACTIVE, ProgramStatus.UNDER_REVIEW, ProgramStatus.DRAFT):
            raise invalid_transition(program.status, t)
        access.require(ctx, "programs.archive")
        reason = require_text(data.reason, "reason", "Archive reason")
        if data.transfer_to_program_id:
            target = program_ref(ctx, data.transfer_to_program_id, "transfer_to_program_id")
            if (
                target is None
                or target.id == program.id
                or target.status
                not in (
                    ProgramStatus.ACTIVE,
                    ProgramStatus.UNDER_REVIEW,
                )
            ):
                raise ValidationFailed(
                    "Transfer target must be another active program",
                    field_errors={"transfer_to_program_id": "Choose another active program"},
                )
            moved_obl = len(
                ctx.db.execute(
                    update(Obligation)
                    .where(Obligation.program_id == program.id, Obligation.workspace_id == ctx.ws_id)
                    .values(program_id=target.id)
                    .returning(Obligation.id)
                ).all()
            )
            ctx.db.execute(
                update(ObligationOccurrence)
                .where(
                    ObligationOccurrence.program_id == program.id,
                    ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL)),
                )
                .values(program_id=target.id)
            )
            moved_act_rows = ctx.db.execute(
                update(Action)
                .where(Action.program_id == program.id, Action.status.not_in(list(ACTION_TERMINAL)))
                .returning(Action.id)
                .values(program_id=target.id)
            ).all()
            moved_act = len(moved_act_rows)
            audit(
                ctx,
                "transfer",
                "program",
                program,
                note=f"Transferred {moved_obl} obligations and {moved_act} open actions to {target.code}",
            )
        open_occ, open_actions = _open_dependents(ctx, program.id)
        if open_occ or open_actions:
            raise Conflict(
                f"Cannot archive: {open_occ} open obligation occurrence(s) and {open_actions} open action(s) "
                "must be transferred, waived/canceled or completed first.",
                code="archive_blocked",
                details={"open_occurrences": open_occ, "open_actions": open_actions},
            )
        program.status = ProgramStatus.ARCHIVED
        program.archive_reason = reason
        program.archived_at = now
    else:
        raise invalid_transition(program.status, t)

    bump(program)
    audit(
        ctx,
        f"transition:{t}",
        "program",
        program,
        before=before,
        after=snapshot(program, AUDIT_FIELDS),
        note=data.reason,
    )
    ctx.db.flush()
    ctx.db.refresh(program)
    return program


def _activation_gate(program: Program) -> None:
    missing = {}
    if program.owner_id is None:
        missing["owner_id"] = "An owner is required before activation"
    if not program.objectives:
        missing["objectives"] = "At least one objective is required before activation"
    if program.next_review_date is None:
        missing["next_review_date"] = "A next review date is required before activation"
    if missing:
        raise ValidationFailed("Program is not ready for activation", field_errors=missing)


def create_program_review(ctx: Ctx, program_id: uuid.UUID, data: ProgramReviewIn) -> ProgramReview:
    program = get_program(ctx, program_id, lock=True)
    access.require(ctx, "programs.review")
    check_version(program, data.expected_version)
    if program.status != ProgramStatus.UNDER_REVIEW:
        raise Conflict("Start a program review before recording its outcome.", code="invalid_transition")
    access.require_independent(ctx.user.id, program.owner_id, what="review")
    if data.period_end < data.period_start:
        raise ValidationFailed(
            "Review period end must be on or after its start", field_errors={"period_end": "Invalid"}
        )
    if data.next_review_date <= ctx.today():
        raise ValidationFailed(
            "Next review date must be in the future", field_errors={"next_review_date": "Must be in the future"}
        )
    consume_record_quota(ctx)
    review = ProgramReview(
        workspace_id=ctx.ws_id,
        program_id=program.id,
        code=next_code(ctx.db, ctx.ws_id, "PRV"),
        period_start=data.period_start,
        period_end=data.period_end,
        progress_summary=data.progress_summary,
        evidence=data.evidence,
        gaps=data.gaps,
        recommendations=data.recommendations,
        next_review_date=data.next_review_date,
        reviewer_id=ctx.user.id,
        decision=data.decision,
        reviewed_at=ctx.now(),
    )
    ctx.db.add(review)
    before = snapshot(program, AUDIT_FIELDS)
    if data.decision != ProgramReviewDecision.RECOMMEND_ARCHIVE:
        program.status = ProgramStatus.ACTIVE
    program.next_review_date = data.next_review_date
    bump(program)
    ctx.db.flush()
    audit(ctx, "create", "program_review", review, after={"decision": data.decision.value, "program": program.code})
    audit(ctx, "review_completed", "program", program, before=before, after=snapshot(program, AUDIT_FIELDS))
    notify(
        ctx.db,
        ctx.ws_id,
        {program.owner_id},
        event_type="program_review_recorded",
        title=f"Program review recorded for {program.code}: {data.decision.value.replace('_', ' ')}",
        resource_type="program",
        resource_id=program.id,
        link=f"/app/programs/{program.id}",
        exclude=ctx.user.id,
    )
    return review
