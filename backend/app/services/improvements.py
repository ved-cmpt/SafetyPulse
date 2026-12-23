"""Improvement initiatives: proposed -> approved -> implementing -> effectiveness_review -> completed | revise.

Measurements must use the baseline's unit and a comparable time window (same length within 25%).
Before/after values are documented observations; the UI states that they do not prove causation.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from app.core.errors import Conflict, Forbidden, ValidationFailed, invalid_transition
from app.models import Improvement, ImprovementMeasurement
from app.models.enums import ImprovementStatus, Role
from app.schemas.work import (
    CalculatedMeasurementIn,
    ImprovementCreate,
    ImprovementTransition,
    ImprovementUpdate,
    MeasurementIn,
)
from app.services import access, actions, metrics
from app.services.context import Ctx, bump, check_version, consume_record_quota, get_or_404
from app.services.records import audit, next_code, notify, snapshot
from app.services.refs import department_ref, program_ref, require_text, user_ref

FIELDS = ["status", "owner_id", "target_review_date", "baseline_value", "target_value", "unit"]
WINDOW_TOLERANCE = 0.25


def get_improvement(ctx: Ctx, improvement_id: uuid.UUID, *, lock: bool = False) -> Improvement:
    access.ensure_visible(ctx, Improvement, improvement_id)
    return get_or_404(ctx, Improvement, improvement_id, lock=lock)


def normalize_unit(unit: str) -> str:
    return " ".join(unit.strip().lower().split())


def create_improvement(ctx: Ctx, data: ImprovementCreate) -> Improvement:
    access.require(ctx, "improvements.create")
    dept = department_ref(ctx, data.department_id)
    program = program_ref(ctx, data.program_id)
    if program is not None and program.department_id != dept.id:
        raise ValidationFailed("Program department must match", field_errors={"program_id": "Different department"})
    user_ref(ctx, data.owner_id, "owner_id", roles=[Role.PROGRAM_OWNER, Role.HSE_COORDINATOR, Role.HSE_MANAGER])
    if normalize_unit(data.unit) != normalize_unit(data.target_unit):
        raise ValidationFailed(
            "Baseline and target must use the same unit", field_errors={"target_unit": "Must match the baseline unit"}
        )
    if data.baseline_period_end < data.baseline_period_start:
        raise ValidationFailed(
            "Baseline period end must be after its start", field_errors={"baseline_period_end": "Invalid period"}
        )
    consume_record_quota(ctx)
    imp = Improvement(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "IMP"),
        title=data.title,
        problem_statement=data.problem_statement,
        program_id=program.id if program else None,
        department_id=dept.id,
        owner_id=data.owner_id,
        metric_name=data.metric_name,
        metric_definition=data.metric_definition,
        baseline_value=data.baseline_value,
        unit=data.unit.strip(),
        baseline_period_start=data.baseline_period_start,
        baseline_period_end=data.baseline_period_end,
        target_value=data.target_value,
        target_unit=data.unit.strip(),
        intervention=data.intervention,
        start_date=data.start_date,
        target_review_date=data.target_review_date,
        external_reference=data.external_reference or None,
        created_by_id=ctx.user.id,
        status=ImprovementStatus.PROPOSED,
    )
    ctx.db.add(imp)
    ctx.db.flush()
    audit(ctx, "create", "improvement", imp, after=snapshot(imp, FIELDS))
    ctx.db.refresh(imp)
    return imp


def update_improvement(ctx: Ctx, improvement_id: uuid.UUID, data: ImprovementUpdate) -> Improvement:
    imp = get_improvement(ctx, improvement_id, lock=True)
    check_version(imp, data.expected_version)
    if imp.status == ImprovementStatus.COMPLETED:
        raise Conflict("Completed improvements are read-only.", code="read_only")
    if not (ctx.user.id == imp.owner_id or ctx.role in (Role.HSE_COORDINATOR, Role.HSE_MANAGER)):
        raise Forbidden("Only the owner or HSE coordination can edit this improvement.")
    before = snapshot(imp, FIELDS)
    fields = data.model_dump(exclude_unset=True, exclude={"expected_version"})
    if "owner_id" in fields:
        user_ref(
            ctx, fields["owner_id"], "owner_id", roles=[Role.PROGRAM_OWNER, Role.HSE_COORDINATOR, Role.HSE_MANAGER]
        )
        if imp.approved_by_id and fields["owner_id"] == imp.approved_by_id:
            raise ValidationFailed("The approver cannot become the owner", field_errors={"owner_id": "Independence"})
    for k, v in fields.items():
        setattr(imp, k, v)
    bump(imp)
    after = snapshot(imp, FIELDS)
    changed = {k: v for k, v in after.items() if before.get(k) != v}
    audit(ctx, "update", "improvement", imp, before={k: before[k] for k in changed}, after=changed)
    ctx.db.flush()
    return imp


def add_measurement(ctx: Ctx, improvement_id: uuid.UUID, data: MeasurementIn) -> ImprovementMeasurement:
    imp = get_improvement(ctx, improvement_id, lock=True)
    check_version(imp, data.expected_version)
    if imp.metric_key is not None:
        raise Conflict(
            "This measure is calculated from saved records. Choose a period and let the system calculate it.",
            code="calculated_metric",
        )
    if normalize_unit(data.unit) != normalize_unit(imp.unit):
        raise ValidationFailed(
            f"Result unit must match the baseline unit ({imp.unit}) so values are comparable",
            field_errors={"unit": f"Must be '{imp.unit}'"},
        )
    return _record(ctx, imp, data)


def add_calculated_measurement(
    ctx: Ctx, improvement_id: uuid.UUID, data: CalculatedMeasurementIn
) -> ImprovementMeasurement:
    """Snapshot of a shared metric for one ended period. The client never supplies the value."""
    imp = get_improvement(ctx, improvement_id, lock=True)
    check_version(imp, data.expected_version)
    if imp.metric_key != metrics.COMPLETENESS_KEY:
        raise Conflict("This initiative records its results by hand.", code="invalid_transition")
    result = metrics.documentation_completeness(
        ctx, metrics.Filters(program_id=imp.program_id, period_from=data.period_start, period_to=data.period_end)
    )
    return _record(ctx, imp, data, result)


def _record(
    ctx: Ctx,
    imp: Improvement,
    data: MeasurementIn | CalculatedMeasurementIn,
    calculated: metrics.Completeness | None = None,
) -> ImprovementMeasurement:
    if imp.status not in (
        ImprovementStatus.IMPLEMENTING,
        ImprovementStatus.EFFECTIVENESS_REVIEW,
        ImprovementStatus.REVISE,
    ):
        raise Conflict(
            "Results are recorded while the initiative is implementing or under effectiveness review.",
            code="invalid_transition",
        )
    if not (ctx.user.id == imp.owner_id or ctx.role in (Role.HSE_COORDINATOR, Role.HSE_MANAGER)):
        raise Forbidden("Only the owner or HSE coordination can record results.")
    if data.period_end < data.period_start:
        raise ValidationFailed("Period end must be on or after its start", field_errors={"period_end": "Invalid"})
    if calculated is not None and data.period_end >= ctx.today():
        raise ValidationFailed(
            "The result period has not ended yet, so there is nothing to compare",
            field_errors={"period_end": "Choose a period that has ended"},
        )
    baseline_days = (imp.baseline_period_end - imp.baseline_period_start).days + 1
    result_days = (data.period_end - data.period_start).days + 1
    if abs(result_days - baseline_days) > baseline_days * WINDOW_TOLERANCE:
        raise ValidationFailed(
            f"Result period ({result_days} days) is not comparable with the baseline period "
            f"({baseline_days} days). Use a window within 25% of the baseline length.",
            field_errors={"period_end": "Window not comparable with baseline"},
        )
    if data.period_start <= imp.baseline_period_end:
        raise ValidationFailed(
            "Result period must start after the baseline period ends",
            field_errors={"period_start": "Overlaps the baseline"},
        )
    if calculated is not None:
        if calculated.value is None:
            raise ValidationFailed(
                "No completion submissions were reviewed in that period, so no rate can be calculated",
                field_errors={"period_start": "No reviewed submissions"},
            )
        value = Decimal(str(calculated.value))
    else:
        assert isinstance(data, MeasurementIn)
        value = data.value
    consume_record_quota(ctx)
    m = ImprovementMeasurement(
        workspace_id=ctx.ws_id,
        improvement_id=imp.id,
        value=value,
        unit=imp.unit,
        period_start=data.period_start,
        period_end=data.period_end,
        numerator=calculated.numerator if calculated else None,
        denominator=calculated.denominator if calculated else None,
        source=calculated.source if calculated else "",
        evidence=data.evidence,
        assessment=data.assessment,
        recorded_by_id=ctx.user.id,
    )
    ctx.db.add(m)
    bump(imp)
    ctx.db.flush()
    audit(
        ctx,
        "measurement_recorded",
        "improvement",
        imp,
        after={"value": str(value), "unit": imp.unit, "period_end": data.period_end.isoformat()},
    )
    return m


def transition_improvement(ctx: Ctx, improvement_id: uuid.UUID, data: ImprovementTransition) -> Improvement:
    imp = get_improvement(ctx, improvement_id, lock=True)
    check_version(imp, data.expected_version)
    t = data.transition
    before = snapshot(imp, FIELDS)
    S = ImprovementStatus
    now = ctx.now()
    is_owner_side = ctx.user.id == imp.owner_id or ctx.role in (Role.HSE_COORDINATOR, Role.HSE_MANAGER)

    if t == "approve":
        if imp.status != S.PROPOSED:
            raise invalid_transition(imp.status, t)
        access.require(ctx, "improvements.approve")
        access.require_independent(ctx.user.id, imp.owner_id, imp.created_by_id, what="approve")
        imp.status = S.APPROVED
        imp.approved_by_id = ctx.user.id
        imp.approved_at = now
    elif t == "start":
        if imp.status not in (S.APPROVED, S.REVISE):
            raise invalid_transition(imp.status, t)
        if not is_owner_side:
            raise Forbidden("Only the owner or HSE coordination can start implementation.")
        imp.status = S.IMPLEMENTING
        imp.start_date = imp.start_date or ctx.today()
    elif t == "begin_effectiveness_review":
        if imp.status != S.IMPLEMENTING:
            raise invalid_transition(imp.status, t)
        if not is_owner_side:
            raise Forbidden("Only the owner or HSE coordination can begin the effectiveness review.")
        if not imp.measurements:
            raise ValidationFailed(
                "Record at least one measured result before the effectiveness review",
                field_errors={"measurements": "No results recorded"},
            )
        imp.status = S.EFFECTIVENESS_REVIEW
    elif t == "complete":
        if imp.status != S.EFFECTIVENESS_REVIEW:
            raise invalid_transition(imp.status, t)
        access.require(ctx, "improvements.approve")
        access.require_independent(ctx.user.id, imp.owner_id, what="complete")
        lessons = data.lessons_learned if data.lessons_learned is not None else imp.lessons_learned
        imp.lessons_learned = require_text(lessons, "lessons_learned", "Lessons learned")
        _total, _verified, unresolved = actions.required_actions_status(ctx, improvement_id=imp.id)
        if unresolved:
            raise Conflict(
                "Required linked actions must be verified first: " + ", ".join(a.code for a in unresolved),
                code="closure_blocked",
                details={"blockers": [a.code for a in unresolved]},
            )
        imp.status = S.COMPLETED
        imp.completed_by_id = ctx.user.id
        imp.completed_at = now
    elif t == "revise":
        if imp.status != S.EFFECTIVENESS_REVIEW:
            raise invalid_transition(imp.status, t)
        access.require(ctx, "improvements.approve")
        imp.revise_reason = require_text(data.reason, "reason", "Revision reason")
        imp.status = S.REVISE
    else:
        raise invalid_transition(imp.status, t)

    bump(imp)
    audit(ctx, f"transition:{t}", "improvement", imp, before=before, after=snapshot(imp, FIELDS), note=data.reason)
    if t in ("approve", "complete", "revise"):
        notify(
            ctx.db,
            ctx.ws_id,
            {imp.owner_id},
            event_type="approval_granted" if t != "revise" else "changes_requested",
            title=f"Improvement {imp.code} {t}d" if t != "revise" else f"Improvement {imp.code} needs revision",
            resource_type="improvement",
            resource_id=imp.id,
            link=f"/app/improvements/{imp.id}",
            exclude=ctx.user.id,
        )
    ctx.db.flush()
    return imp
