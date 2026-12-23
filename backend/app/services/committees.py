"""Safety committees and meetings.

Meeting lifecycle: planned -> held -> minutes_draft -> reviewed -> finalized (canceled from planned).
Minutes are drafted by the chair/coordinator; an independent authorized person (not the minutes
author) reviews and finalizes. Finalized minutes are read-only; an amendment records a reason and
creates a new minutes revision, returning the meeting to minutes_draft.
"""

from __future__ import annotations

import uuid
from collections import Counter

from sqlalchemy import delete, func, select

from app.core.errors import Conflict, Forbidden, ValidationFailed, invalid_transition
from app.models import (
    Action,
    AgendaItem,
    Committee,
    CommitteeMember,
    CommitteeProgram,
    Meeting,
    MeetingAttendee,
    MeetingDecision,
    MinutesRevision,
)
from app.models.enums import (
    ACTION_TERMINAL,
    ActionSource,
    AttendeeStatus,
    MeetingStatus,
    MinutesStatus,
    Priority,
    Role,
)
from app.schemas.work import (
    ActionCreate,
    AgendaUpdateIn,
    CommitteeCreate,
    CommitteeUpdate,
    MeetingCreate,
    MeetingDecisionIn,
    MeetingTransition,
    MeetingUpdate,
    MinutesIn,
)
from app.services import access, actions
from app.services.context import Ctx, bump, check_version, consume_record_quota, get_or_404
from app.services.records import audit, next_code, notify, snapshot
from app.services.refs import department_ref, program_ref, require_text, user_ref

MEETING_FIELDS = ["status", "title", "scheduled_start", "scheduled_end", "held_at", "finalized_at"]
COMMITTEE_FIELDS = ["name", "status", "chair_id", "coordinator_id", "meeting_frequency"]


def get_committee(ctx: Ctx, committee_id: uuid.UUID, *, lock: bool = False) -> Committee:
    access.ensure_visible(ctx, Committee, committee_id)
    return get_or_404(ctx, Committee, committee_id, lock=lock)


def get_meeting(ctx: Ctx, meeting_id: uuid.UUID, *, lock: bool = False) -> Meeting:
    access.ensure_visible(ctx, Meeting, meeting_id)
    return get_or_404(ctx, Meeting, meeting_id, lock=lock)


def _set_members(ctx: Ctx, committee: Committee, member_ids: list[uuid.UUID]) -> None:
    ids = list(dict.fromkeys([committee.chair_id, committee.coordinator_id, *member_ids]))
    for uid in ids:
        user_ref(ctx, uid, "member_ids")
    ctx.db.execute(delete(CommitteeMember).where(CommitteeMember.committee_id == committee.id))
    for uid in ids:
        role = (
            "chair" if uid == committee.chair_id else ("coordinator" if uid == committee.coordinator_id else "member")
        )
        ctx.db.add(CommitteeMember(workspace_id=ctx.ws_id, committee_id=committee.id, user_id=uid, member_role=role))


def _set_programs(ctx: Ctx, committee: Committee, program_ids: list[uuid.UUID]) -> None:
    ctx.db.execute(delete(CommitteeProgram).where(CommitteeProgram.committee_id == committee.id))
    for pid in dict.fromkeys(program_ids):
        program_ref(ctx, pid, "program_ids")
        ctx.db.add(CommitteeProgram(workspace_id=ctx.ws_id, committee_id=committee.id, program_id=pid))


def create_committee(ctx: Ctx, data: CommitteeCreate) -> Committee:
    access.require(ctx, "committees.manage")
    dept = department_ref(ctx, data.department_id)
    user_ref(ctx, data.chair_id, "chair_id", roles=[Role.HSE_MANAGER, Role.HSE_COORDINATOR, Role.PROGRAM_OWNER])
    user_ref(ctx, data.coordinator_id, "coordinator_id", roles=[Role.HSE_COORDINATOR, Role.HSE_MANAGER])
    if data.chair_id == data.coordinator_id:
        raise ValidationFailed(
            "Chair and coordinator must be different people",
            field_errors={"coordinator_id": "Choose a different person"},
        )
    consume_record_quota(ctx)
    committee = Committee(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "COM", 2),
        name=data.name,
        purpose=data.purpose,
        department_id=dept.id,
        chair_id=data.chair_id,
        coordinator_id=data.coordinator_id,
        meeting_frequency=data.meeting_frequency,
    )
    ctx.db.add(committee)
    ctx.db.flush()
    _set_members(ctx, committee, data.member_ids)
    _set_programs(ctx, committee, data.program_ids)
    audit(ctx, "create", "committee", committee, after=snapshot(committee, COMMITTEE_FIELDS))
    ctx.db.flush()
    ctx.db.refresh(committee)
    return committee


def update_committee(ctx: Ctx, committee_id: uuid.UUID, data: CommitteeUpdate) -> Committee:
    committee = get_committee(ctx, committee_id, lock=True)
    access.require(ctx, "committees.manage")
    check_version(committee, data.expected_version)
    before = snapshot(committee, COMMITTEE_FIELDS)
    fields = data.model_dump(exclude_unset=True, exclude={"expected_version", "member_ids", "program_ids"})
    if "chair_id" in fields:
        user_ref(
            ctx, fields["chair_id"], "chair_id", roles=[Role.HSE_MANAGER, Role.HSE_COORDINATOR, Role.PROGRAM_OWNER]
        )
    if "coordinator_id" in fields:
        user_ref(ctx, fields["coordinator_id"], "coordinator_id", roles=[Role.HSE_COORDINATOR, Role.HSE_MANAGER])
    for k, v in fields.items():
        setattr(committee, k, v)
    if committee.chair_id == committee.coordinator_id:
        raise ValidationFailed(
            "Chair and coordinator must be different people",
            field_errors={"coordinator_id": "Choose a different person"},
        )
    if data.member_ids is not None or {"chair_id", "coordinator_id"} & fields.keys():
        current = [m.user_id for m in committee.members]
        _set_members(ctx, committee, data.member_ids if data.member_ids is not None else current)
    if data.program_ids is not None:
        _set_programs(ctx, committee, data.program_ids)
    bump(committee)
    after = snapshot(committee, COMMITTEE_FIELDS)
    changed = {k: v for k, v in after.items() if before.get(k) != v}
    audit(
        ctx,
        "assignment_change" if {"chair_id", "coordinator_id"} & changed.keys() else "update",
        "committee",
        committee,
        before={k: before[k] for k in changed},
        after=changed,
    )
    ctx.db.flush()
    ctx.db.refresh(committee)
    return committee


def _can_manage_meeting(ctx: Ctx, committee: Committee) -> bool:
    return ctx.role in (Role.HSE_COORDINATOR, Role.HSE_MANAGER) or ctx.user.id in (
        committee.chair_id,
        committee.coordinator_id,
    )


def create_meeting(ctx: Ctx, data: MeetingCreate) -> Meeting:
    committee = get_committee(ctx, data.committee_id)
    if not _can_manage_meeting(ctx, committee):
        raise Forbidden("Only the committee chair, coordinator or HSE coordination can schedule meetings.")
    if data.scheduled_end <= data.scheduled_start:
        raise ValidationFailed(
            "Meeting must end after it starts", field_errors={"scheduled_end": "Must be after start"}
        )
    consume_record_quota(ctx)
    meeting = Meeting(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "MTG"),
        committee_id=committee.id,
        department_id=committee.department_id,
        title=data.title,
        scheduled_start=data.scheduled_start,
        scheduled_end=data.scheduled_end,
        location=data.location,
        status=MeetingStatus.PLANNED,
        created_by_id=ctx.user.id,
    )
    ctx.db.add(meeting)
    ctx.db.flush()
    for m in committee.members:
        ctx.db.add(
            MeetingAttendee(
                workspace_id=ctx.ws_id, meeting_id=meeting.id, user_id=m.user_id, status=AttendeeStatus.INVITED
            )
        )
    _replace_agenda(ctx, meeting, data.agenda)
    audit(ctx, "create", "meeting", meeting, after=snapshot(meeting, MEETING_FIELDS))
    notify(
        ctx.db,
        ctx.ws_id,
        {m.user_id for m in committee.members},
        event_type="meeting_scheduled",
        title=f"Meeting scheduled: {meeting.title}",
        resource_type="meeting",
        resource_id=meeting.id,
        link=f"/app/meetings/{meeting.id}",
        priority=Priority.LOW,
        exclude=ctx.user.id,
    )
    ctx.db.flush()
    return meeting


def _replace_agenda(ctx: Ctx, meeting: Meeting, items: list) -> None:
    referenced = ctx.db.scalar(
        select(func.count())
        .select_from(MeetingDecision)
        .where(MeetingDecision.meeting_id == meeting.id, MeetingDecision.agenda_item_id.is_not(None))
    )
    existing = list(
        ctx.db.scalars(select(AgendaItem).where(AgendaItem.meeting_id == meeting.id).order_by(AgendaItem.sequence))
    )
    if referenced:
        # decisions reference agenda items: update in place by position, never delete referenced rows
        if len(items) < len(existing):
            raise Conflict("Agenda items linked to decisions cannot be removed.", code="read_only")
        for i, item in enumerate(items):
            if item.owner_id:
                user_ref(ctx, item.owner_id, "owner_id")
            if i < len(existing):
                row = existing[i]
                row.title, row.owner_id, row.description, row.outcome = (
                    item.title,
                    item.owner_id,
                    item.description,
                    item.outcome,
                )
            else:
                ctx.db.add(
                    AgendaItem(
                        workspace_id=ctx.ws_id,
                        meeting_id=meeting.id,
                        sequence=i + 1,
                        title=item.title,
                        owner_id=item.owner_id,
                        description=item.description,
                        outcome=item.outcome,
                    )
                )
        return
    ctx.db.execute(delete(AgendaItem).where(AgendaItem.meeting_id == meeting.id))
    ctx.db.flush()
    for i, item in enumerate(items):
        if item.owner_id:
            user_ref(ctx, item.owner_id, "owner_id")
        ctx.db.add(
            AgendaItem(
                workspace_id=ctx.ws_id,
                meeting_id=meeting.id,
                sequence=i + 1,
                title=item.title,
                owner_id=item.owner_id,
                description=item.description,
                outcome=item.outcome,
            )
        )


def update_meeting(ctx: Ctx, meeting_id: uuid.UUID, data: MeetingUpdate) -> Meeting:
    meeting = get_meeting(ctx, meeting_id, lock=True)
    committee = meeting.committee
    if not _can_manage_meeting(ctx, committee):
        raise Forbidden("Only the committee chair, coordinator or HSE coordination can edit meetings.")
    check_version(meeting, data.expected_version)
    if meeting.status in (MeetingStatus.FINALIZED, MeetingStatus.CANCELED):
        raise Conflict("Finalized or canceled meetings are read-only.", code="read_only")
    before = snapshot(meeting, MEETING_FIELDS)
    schedule = data.model_dump(exclude_unset=True, include={"title", "scheduled_start", "scheduled_end", "location"})
    if schedule and meeting.status != MeetingStatus.PLANNED:
        raise Conflict("Schedule details can only change while the meeting is planned.", code="read_only")
    for k, v in schedule.items():
        setattr(meeting, k, v)
    if meeting.scheduled_end <= meeting.scheduled_start:
        raise ValidationFailed(
            "Meeting must end after it starts", field_errors={"scheduled_end": "Must be after start"}
        )
    if data.attendance is not None:
        if meeting.status == MeetingStatus.PLANNED:
            raise Conflict("Attendance is recorded once the meeting has been held.", code="invalid_transition")
        rows = {
            a.user_id: a
            for a in ctx.db.scalars(select(MeetingAttendee).where(MeetingAttendee.meeting_id == meeting.id))
        }
        for entry in data.attendance:
            row = rows.get(entry.user_id)
            if row is None:
                raise ValidationFailed(
                    "Attendee is not on this meeting's invite list", field_errors={"attendance": "Unknown attendee"}
                )
            row.status = entry.status
    bump(meeting)
    audit(ctx, "update", "meeting", meeting, before=before, after=snapshot(meeting, MEETING_FIELDS))
    ctx.db.flush()
    return meeting


def set_agenda(ctx: Ctx, meeting_id: uuid.UUID, data: AgendaUpdateIn) -> Meeting:
    meeting = get_meeting(ctx, meeting_id, lock=True)
    if not _can_manage_meeting(ctx, meeting.committee):
        raise Forbidden("Only the committee chair, coordinator or HSE coordination can edit the agenda.")
    check_version(meeting, data.expected_version)
    if meeting.status in (MeetingStatus.FINALIZED, MeetingStatus.CANCELED, MeetingStatus.REVIEWED):
        raise Conflict("The agenda is read-only once minutes are reviewed or finalized.", code="read_only")
    _replace_agenda(ctx, meeting, data.items)
    bump(meeting)
    audit(ctx, "agenda_updated", "meeting", meeting, after={"items": len(data.items)})
    ctx.db.flush()
    return meeting


def current_minutes(ctx: Ctx, meeting_id: uuid.UUID) -> MinutesRevision | None:
    return ctx.db.scalar(
        select(MinutesRevision)
        .where(MinutesRevision.meeting_id == meeting_id)
        .order_by(MinutesRevision.revision_number.desc())
        .limit(1)
    )


def save_minutes(ctx: Ctx, meeting_id: uuid.UUID, data: MinutesIn) -> Meeting:
    meeting = get_meeting(ctx, meeting_id, lock=True)
    if not _can_manage_meeting(ctx, meeting.committee):
        raise Forbidden("Only the committee chair, coordinator or HSE coordination can draft minutes.")
    check_version(meeting, data.expected_version)
    latest = current_minutes(ctx, meeting.id)
    before = snapshot(meeting, MEETING_FIELDS)
    if meeting.status in (MeetingStatus.PLANNED, MeetingStatus.CANCELED):
        raise Conflict("Minutes can only be recorded after the meeting is held.", code="invalid_transition")
    if meeting.status == MeetingStatus.FINALIZED:
        reason = require_text(data.amendment_reason, "amendment_reason", "Amendment reason")
        consume_record_quota(ctx)
        assert latest is not None
        ctx.db.add(
            MinutesRevision(
                workspace_id=ctx.ws_id,
                meeting_id=meeting.id,
                revision_number=latest.revision_number + 1,
                body_markdown=data.body_markdown,
                author_id=ctx.user.id,
                status=MinutesStatus.DRAFT,
                amendment_reason=reason,
            )
        )
        meeting.status = MeetingStatus.MINUTES_DRAFT
        meeting.reviewed_at = meeting.reviewed_by_id = None
        action = "minutes_amendment"
    elif latest is not None and latest.status == MinutesStatus.DRAFT:
        if latest.author_id != ctx.user.id:
            raise Forbidden("Only the author of the draft minutes can edit them.")
        latest.body_markdown = data.body_markdown
        if meeting.status == MeetingStatus.REVIEWED:
            meeting.status = MeetingStatus.MINUTES_DRAFT  # edits invalidate the review
            meeting.reviewed_at = meeting.reviewed_by_id = None
        action = "minutes_updated"
    else:
        consume_record_quota(ctx)
        ctx.db.add(
            MinutesRevision(
                workspace_id=ctx.ws_id,
                meeting_id=meeting.id,
                revision_number=1,
                body_markdown=data.body_markdown,
                author_id=ctx.user.id,
                status=MinutesStatus.DRAFT,
            )
        )
        meeting.status = MeetingStatus.MINUTES_DRAFT
        action = "minutes_drafted"
    bump(meeting)
    audit(
        ctx,
        action,
        "meeting",
        meeting,
        before=before,
        after=snapshot(meeting, MEETING_FIELDS),
        note=data.amendment_reason,
    )
    ctx.db.flush()
    return meeting


def record_decision(ctx: Ctx, meeting_id: uuid.UUID, data: MeetingDecisionIn) -> MeetingDecision:
    meeting = get_meeting(ctx, meeting_id, lock=True)
    committee = meeting.committee
    if not _can_manage_meeting(ctx, committee):
        raise Forbidden("Only the committee chair, coordinator or HSE coordination can record decisions.")
    check_version(meeting, data.expected_version)
    if meeting.status not in (MeetingStatus.HELD, MeetingStatus.MINUTES_DRAFT):
        raise Conflict(
            "Decisions are recorded after the meeting is held and before minutes are reviewed.",
            code="invalid_transition",
        )
    if data.agenda_item_id:
        item = ctx.db.scalar(
            select(AgendaItem).where(AgendaItem.id == data.agenda_item_id, AgendaItem.meeting_id == meeting.id)
        )
        if item is None:
            raise ValidationFailed(
                "Agenda item is not part of this meeting", field_errors={"agenda_item_id": "Unknown agenda item"}
            )
    program = program_ref(ctx, data.program_id)
    if program is not None:
        linked = {p.program_id for p in committee.program_links}
        if program.id not in linked and program.department_id != committee.department_id:
            raise ValidationFailed(
                "Program is outside this committee's scope", field_errors={"program_id": "Not linked to this committee"}
            )
    consume_record_quota(ctx)
    decision = MeetingDecision(
        workspace_id=ctx.ws_id,
        code=next_code(ctx.db, ctx.ws_id, "DEC"),
        meeting_id=meeting.id,
        agenda_item_id=data.agenda_item_id,
        decision_text=data.decision_text,
        program_id=program.id if program else None,
        department_id=program.department_id if program else committee.department_id,
        recorded_by_id=ctx.user.id,
    )
    ctx.db.add(decision)
    ctx.db.flush()
    audit(ctx, "decision_recorded", "meeting", meeting, after={"decision": decision.code})
    for a in data.actions:
        actions.create_action(
            ctx,
            ActionCreate(
                title=a.title,
                description=a.description,
                source_type=ActionSource.MEETING_DECISION,
                source_id=decision.id,
                assignee_id=a.assignee_id,
                due_date=a.due_date,
                priority=a.priority,
                completion_criteria=a.completion_criteria,
            ),
            skip_capability=True,
        )
    bump(meeting)
    ctx.db.flush()
    return decision


def transition_meeting(ctx: Ctx, meeting_id: uuid.UUID, data: MeetingTransition) -> Meeting:
    meeting = get_meeting(ctx, meeting_id, lock=True)
    committee = meeting.committee
    check_version(meeting, data.expected_version)
    t = data.transition
    before = snapshot(meeting, MEETING_FIELDS)
    now = ctx.now()
    minutes = current_minutes(ctx, meeting.id)

    if t == "mark_held":
        if meeting.status != MeetingStatus.PLANNED:
            raise invalid_transition(meeting.status, t)
        if not _can_manage_meeting(ctx, committee):
            raise Forbidden("Only the chair, coordinator or HSE coordination can mark a meeting held.")
        if meeting.scheduled_start > now:
            raise Conflict("A meeting cannot be marked held before its scheduled start.", code="invalid_transition")
        meeting.status = MeetingStatus.HELD
        meeting.held_at = now
    elif t == "cancel":
        if meeting.status != MeetingStatus.PLANNED:
            raise invalid_transition(meeting.status, t)
        if not _can_manage_meeting(ctx, committee):
            raise Forbidden("Only the chair, coordinator or HSE coordination can cancel a meeting.")
        meeting.cancel_reason = require_text(data.reason, "reason", "Cancellation reason")
        meeting.status = MeetingStatus.CANCELED
    elif t == "review":
        if meeting.status != MeetingStatus.MINUTES_DRAFT or minutes is None:
            raise invalid_transition(meeting.status, t)
        if not (ctx.role in (Role.HSE_COORDINATOR, Role.HSE_MANAGER) or ctx.user.id == committee.chair_id):
            raise Forbidden("Only HSE coordination or the committee chair can review minutes.")
        access.require_independent(ctx.user.id, minutes.author_id, what="review")
        if data.approve is False:
            reason = require_text(data.reason, "reason", "Return reason")
            notify(
                ctx.db,
                ctx.ws_id,
                {minutes.author_id},
                event_type="changes_requested",
                title=f"Minutes returned for {meeting.title}: {reason[:80]}",
                resource_type="meeting",
                resource_id=meeting.id,
                link=f"/app/meetings/{meeting.id}",
                exclude=ctx.user.id,
            )
        else:
            meeting.status = MeetingStatus.REVIEWED
            meeting.reviewed_at = now
            meeting.reviewed_by_id = ctx.user.id
    elif t == "finalize":
        if meeting.status != MeetingStatus.REVIEWED or minutes is None:
            raise invalid_transition(meeting.status, t)
        if not (access.can(ctx, "meetings.finalize") or ctx.user.id == committee.chair_id):
            raise Forbidden("Only HSE coordination or the committee chair can finalize minutes.")
        access.require_independent(ctx.user.id, minutes.author_id, what="finalize")
        previous = ctx.db.scalars(
            select(MinutesRevision).where(
                MinutesRevision.meeting_id == meeting.id, MinutesRevision.status == MinutesStatus.FINALIZED
            )
        )
        for p in previous:
            p.status = MinutesStatus.SUPERSEDED
        minutes.status = MinutesStatus.FINALIZED
        minutes.finalized_at = now
        meeting.status = MeetingStatus.FINALIZED
        meeting.finalized_at = now
        meeting.finalized_by_id = ctx.user.id
        open_actions = ctx.db.scalars(
            select(Action)
            .join(MeetingDecision, MeetingDecision.id == Action.meeting_decision_id)
            .where(MeetingDecision.meeting_id == meeting.id, Action.status.not_in(list(ACTION_TERMINAL)))
        ).all()
        for a in open_actions:
            notify(
                ctx.db,
                ctx.ws_id,
                {a.assignee_id},
                event_type="meeting_follow_up",
                title=f"Follow-up from {meeting.title}: {a.code} due {a.due_date.isoformat()}",
                resource_type="action",
                resource_id=a.id,
                link=f"/app/actions/{a.id}",
                dedupe_key=f"meeting_follow_up:{meeting.id}:{a.id}:{minutes.revision_number}",
            )
    else:
        raise invalid_transition(meeting.status, t)

    bump(meeting)
    audit(
        ctx,
        f"transition:{t}",
        "meeting",
        meeting,
        before=before,
        after=snapshot(meeting, MEETING_FIELDS),
        note=data.reason,
    )
    ctx.db.flush()
    return meeting


def attendance_counts(attendees: list[MeetingAttendee]) -> dict[str, int]:
    counts = Counter(a.status.value for a in attendees)
    return {s.value: counts.get(s.value, 0) for s in AttendeeStatus}
