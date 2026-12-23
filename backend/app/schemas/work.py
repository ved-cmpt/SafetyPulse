from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import (
    ActionCategory,
    ActionSource,
    ActionStatus,
    AttendeeStatus,
    ChangeStatus,
    CommitteeStatus,
    EffectivenessOutcome,
    ImprovementStatus,
    MeetingFrequency,
    MeetingStatus,
    MinutesStatus,
    Priority,
    SubmissionDecision,
)
from app.schemas.common import (
    ORM,
    DeptRef,
    LongText,
    OptShortText,
    ProgramRef,
    RequiredText,
    ShortText,
    TransitionBase,
    UserRef,
)


# ---- committees & meetings -------------------------------------------------------------
class CommitteeCreate(BaseModel):
    name: ShortText
    purpose: LongText = ""
    department_id: uuid.UUID
    chair_id: uuid.UUID
    coordinator_id: uuid.UUID
    meeting_frequency: MeetingFrequency
    member_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    program_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class CommitteeUpdate(BaseModel):
    expected_version: int
    name: ShortText | None = None
    purpose: LongText | None = None
    chair_id: uuid.UUID | None = None
    coordinator_id: uuid.UUID | None = None
    meeting_frequency: MeetingFrequency | None = None
    status: CommitteeStatus | None = None
    member_ids: list[uuid.UUID] | None = Field(default=None, max_length=30)
    program_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)


class CommitteeMemberOut(ORM):
    id: uuid.UUID
    user: UserRef
    member_role: str


class CommitteeOut(ORM):
    id: uuid.UUID
    code: str
    name: str
    purpose: str
    department: DeptRef
    chair: UserRef
    coordinator: UserRef
    meeting_frequency: MeetingFrequency
    status: CommitteeStatus
    version: int
    members: list[CommitteeMemberOut]
    programs: list[ProgramRef] = []
    next_meeting: datetime | None = None
    open_actions: int = 0
    meetings_count: int = 0


class MeetingCreate(BaseModel):
    committee_id: uuid.UUID
    title: ShortText
    scheduled_start: datetime
    scheduled_end: datetime
    location: OptShortText = ""
    agenda: list[AgendaItemIn] = Field(default_factory=list, max_length=30)


class MeetingUpdate(BaseModel):
    expected_version: int
    title: ShortText | None = None
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    location: OptShortText | None = None
    attendance: list[AttendanceIn] | None = None


class AttendanceIn(BaseModel):
    user_id: uuid.UUID
    status: AttendeeStatus


class AgendaItemIn(BaseModel):
    title: ShortText
    owner_id: uuid.UUID | None = None
    description: LongText = ""
    outcome: LongText = ""


class AgendaUpdateIn(BaseModel):
    expected_version: int | None = None
    items: list[AgendaItemIn] = Field(max_length=30)


class MinutesIn(BaseModel):
    expected_version: int | None = None
    body_markdown: LongText = Field(min_length=1)
    amendment_reason: str | None = Field(default=None, max_length=2000)


class DecisionActionIn(BaseModel):
    title: ShortText
    description: LongText = ""
    assignee_id: uuid.UUID
    due_date: date
    priority: Priority = Priority.MEDIUM
    completion_criteria: RequiredText


class MeetingDecisionIn(BaseModel):
    expected_version: int | None = None
    agenda_item_id: uuid.UUID | None = None
    decision_text: RequiredText
    program_id: uuid.UUID | None = None
    actions: list[DecisionActionIn] = Field(default_factory=list, max_length=10)


class MeetingTransition(TransitionBase):
    approve: bool | None = Field(default=None, description="review: true marks minutes reviewed, false returns")


class AttendeeOut(ORM):
    id: uuid.UUID
    user: UserRef
    status: AttendeeStatus


class AgendaItemOut(ORM):
    id: uuid.UUID
    sequence: int
    title: str
    owner: UserRef | None
    description: str
    outcome: str


class MinutesOut(ORM):
    id: uuid.UUID
    revision_number: int
    body_markdown: str
    author: UserRef
    status: MinutesStatus
    amendment_reason: str | None
    finalized_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ActionBrief(ORM):
    id: uuid.UUID
    code: str
    title: str
    status: ActionStatus
    due_date: date
    assignee: UserRef
    is_required: bool


class MeetingDecisionOut(ORM):
    id: uuid.UUID
    code: str
    agenda_item_id: uuid.UUID | None
    decision_text: str
    program_id: uuid.UUID | None
    recorded_by: UserRef
    created_at: datetime
    actions: list[ActionBrief] = []


class CommitteeRef(ORM):
    id: uuid.UUID
    code: str
    name: str
    chair_id: uuid.UUID
    coordinator_id: uuid.UUID


class MeetingOut(ORM):
    id: uuid.UUID
    code: str
    committee: CommitteeRef
    department_id: uuid.UUID
    title: str
    scheduled_start: datetime
    scheduled_end: datetime
    location: str
    status: MeetingStatus
    held_at: datetime | None
    reviewed_at: datetime | None
    finalized_at: datetime | None
    cancel_reason: str | None
    version: int
    attendance_counts: dict[str, int] = {}
    open_actions: int = 0


class MeetingDetail(MeetingOut):
    attendees: list[AttendeeOut] = []
    agenda: list[AgendaItemOut] = []
    minutes: list[MinutesOut] = []
    decisions: list[MeetingDecisionOut] = []
    reviewed_by: UserRef | None = None
    finalized_by: UserRef | None = None


# ---- actions -----------------------------------------------------------------------------
class ActionCreate(BaseModel):
    title: ShortText
    description: LongText = ""
    source_type: ActionSource
    source_id: uuid.UUID
    assignee_id: uuid.UUID
    verifier_id: uuid.UUID | None = None
    priority: Priority = Priority.MEDIUM
    due_date: date
    completion_criteria: RequiredText
    category: ActionCategory | None = None
    is_required: bool = True
    external_reference: OptShortText | None = Field(
        default=None, description="Optional fictional external reference, e.g. an incident ID in another system"
    )


class ActionUpdate(BaseModel):
    expected_version: int
    title: ShortText | None = None
    description: LongText | None = None
    assignee_id: uuid.UUID | None = None
    verifier_id: uuid.UUID | None = None
    priority: Priority | None = None
    due_date: date | None = None
    completion_criteria: RequiredText | None = None
    category: ActionCategory | None = None
    external_reference: OptShortText | None = None
    change_reason: str | None = Field(default=None, max_length=2000)


class ActionTransition(TransitionBase):
    completion_summary: LongText | None = None
    evidence_reference: str | None = Field(default=None, max_length=300)


class ActionEventOut(ORM):
    id: uuid.UUID
    event_type: str
    actor: UserRef
    from_status: str | None
    to_status: str | None
    note: str
    details: dict | None
    created_at: datetime


class SourceRef(BaseModel):
    type: ActionSource
    id: uuid.UUID
    code: str
    label: str
    link: str


class ActionSubmissionOut(ORM):
    id: uuid.UUID
    attempt: int
    summary: str
    evidence_reference: str | None
    submitted_by: UserRef
    submitted_at: datetime
    decision: SubmissionDecision | None
    reviewer: UserRef | None
    reviewed_at: datetime | None
    decision_reason: str | None


class ActionOut(ORM):
    id: uuid.UUID
    code: str
    title: str
    description: str
    source_type: ActionSource
    program: ProgramRef | None
    department: DeptRef
    assignee: UserRef
    verifier: UserRef | None
    verified_by: UserRef | None
    priority: Priority
    due_date: date
    completion_criteria: str
    category: ActionCategory | None
    status: ActionStatus
    is_required: bool
    external_reference: str | None
    completion_summary: str | None
    submitted_at: datetime | None
    verified_at: datetime | None
    cancel_reason: str | None
    reopened_count: int
    version: int
    created_at: datetime
    is_overdue: bool = False
    source: SourceRef | None = None


class ActionDetail(ActionOut):
    events: list[ActionEventOut] = []
    submissions: list[ActionSubmissionOut] = []


# ---- change management ---------------------------------------------------------------------
class ChangeContent(BaseModel):
    reason: LongText = ""
    current_state: LongText = ""
    proposed_state: LongText = ""
    impact_people: LongText = ""
    impact_processes: LongText = ""
    impact_documentation: LongText = ""
    impact_training: LongText = ""
    impact_safety_environment: LongText = ""
    risk_summary: LongText = ""
    implementation_plan: LongText = ""
    communication_training_needs: LongText = ""
    rollback_plan: LongText = ""
    effectiveness_review_plan: LongText = ""
    success_criteria: LongText = ""
    affected_document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    documents_requiring_revision: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    affected_program_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    affected_department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class ChangeCreate(ChangeContent):
    title: ShortText
    owner_id: uuid.UUID
    department_id: uuid.UUID
    target_date: date | None = None
    external_reference: OptShortText | None = None


class ChangeUpdate(ChangeContent):
    expected_version: int
    title: ShortText | None = None
    owner_id: uuid.UUID | None = None
    target_date: date | None = None


class ChangeVersionCreate(ChangeContent):
    expected_version: int | None = None
    revision_note: RequiredText


class ImplementationActionIn(BaseModel):
    title: ShortText
    assignee_id: uuid.UUID
    due_date: date
    completion_criteria: RequiredText
    priority: Priority = Priority.MEDIUM
    is_required: bool = True


class ChangeTransition(TransitionBase):
    reviewer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    consulted_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    final_approver_id: uuid.UUID | None = None
    due_date: date | None = None
    actions: list[ImplementationActionIn] = Field(default_factory=list, max_length=10)
    effectiveness_result: LongText | None = None
    effectiveness_outcome: EffectivenessOutcome | None = None
    effectiveness_due_date: date | None = None
    closure_exception_rationale: str | None = Field(default=None, max_length=2000)


class ChangeVersionOut(ORM):
    id: uuid.UUID
    version_number: int
    reason: str
    current_state: str
    proposed_state: str
    impact_people: str
    impact_processes: str
    impact_documentation: str
    impact_training: str
    impact_safety_environment: str
    risk_summary: str
    implementation_plan: str
    communication_training_needs: str
    rollback_plan: str
    effectiveness_review_plan: str
    success_criteria: str
    content_hash: str
    frozen_at: datetime | None
    revision_note: str | None
    created_at: datetime
    affected_documents: list[AffectedDocOut] = []
    affected_programs: list[ProgramRef] = []
    affected_departments: list[DeptRef] = []


class AffectedDocOut(BaseModel):
    document_id: uuid.UUID
    code: str
    title: str
    requires_revision: bool
    linked_revision_id: uuid.UUID | None = None
    linked_revision_label: str | None = None
    linked_revision_status: str | None = None


class ClosureCheck(BaseModel):
    ready: bool
    blockers: list[str]
    required_actions_total: int
    required_actions_verified: int
    required_document_revisions: int
    published_document_revisions: int
    effectiveness_recorded: bool


class ChangeOut(ORM):
    id: uuid.UUID
    code: str
    title: str
    proposer: UserRef
    owner: UserRef
    department: DeptRef
    target_date: date | None
    status: ChangeStatus
    decision_reason: str | None
    approved_at: datetime | None
    approved_version_id: uuid.UUID | None
    implementation_started_at: datetime | None
    effectiveness_due_date: date | None
    effectiveness_result: str | None
    effectiveness_outcome: EffectivenessOutcome | None
    effectiveness_reviewed_at: datetime | None
    closure_exception_rationale: str | None
    closed_at: datetime | None
    external_reference: str | None
    affected_teams: list[str]
    follow_up_start: date | None
    follow_up_end: date | None
    version: int
    created_at: datetime
    current_version_number: int = 0


class ChangeDetail(ChangeOut):
    versions: list[ChangeVersionOut] = []
    actions: list[ActionBrief] = []
    reviews: list[ReviewBrief] = []
    closure: ClosureCheck | None = None
    related_action: ActionBrief | None = None


class ReviewBrief(BaseModel):
    id: uuid.UUID
    code: str
    round_number: int
    status: str
    version_number: int | None = None
    due_date: date


# ---- improvements --------------------------------------------------------------------------
class ImprovementCreate(BaseModel):
    title: ShortText
    problem_statement: RequiredText
    program_id: uuid.UUID | None = None
    department_id: uuid.UUID
    owner_id: uuid.UUID
    metric_name: ShortText
    metric_definition: RequiredText
    baseline_value: Decimal = Field(max_digits=14, decimal_places=4)
    unit: ShortText
    baseline_period_start: date
    baseline_period_end: date
    target_value: Decimal = Field(max_digits=14, decimal_places=4)
    target_unit: ShortText
    intervention: RequiredText
    start_date: date | None = None
    target_review_date: date
    external_reference: OptShortText | None = None


class ImprovementUpdate(BaseModel):
    expected_version: int
    title: ShortText | None = None
    problem_statement: RequiredText | None = None
    intervention: RequiredText | None = None
    owner_id: uuid.UUID | None = None
    target_review_date: date | None = None
    lessons_learned: LongText | None = None
    external_reference: OptShortText | None = None


class MeasurementIn(BaseModel):
    expected_version: int | None = None
    value: Decimal = Field(max_digits=14, decimal_places=4)
    unit: ShortText
    period_start: date
    period_end: date
    evidence: RequiredText
    assessment: LongText = ""


class ImprovementTransition(TransitionBase):
    lessons_learned: LongText | None = None


class CalculatedMeasurementIn(BaseModel):
    """The server calculates the value; the client only chooses a period that has ended."""

    expected_version: int | None = None
    period_start: date
    period_end: date
    evidence: LongText = ""
    assessment: LongText = ""


class MeasurementOut(ORM):
    id: uuid.UUID
    value: Decimal
    unit: str
    period_start: date
    period_end: date
    numerator: int | None
    denominator: int | None
    source: str
    evidence: str
    assessment: str
    recorded_by: UserRef
    created_at: datetime


class ImprovementOut(ORM):
    id: uuid.UUID
    code: str
    title: str
    problem_statement: str
    program: ProgramRef | None
    department: DeptRef
    owner: UserRef
    metric_name: str
    metric_definition: str
    baseline_value: Decimal
    unit: str
    baseline_period_start: date
    baseline_period_end: date
    target_value: Decimal
    target_unit: str
    intervention: str
    start_date: date | None
    target_review_date: date
    status: ImprovementStatus
    lessons_learned: str
    revise_reason: str | None
    metric_key: str | None
    baseline_numerator: int | None
    baseline_denominator: int | None
    baseline_source: str
    external_reference: str | None
    approved_at: datetime | None
    completed_at: datetime | None
    version: int
    created_at: datetime
    latest_value: Decimal | None = None
    latest_period_end: date | None = None


class ImprovementDetail(ImprovementOut):
    measurements: list[MeasurementOut] = []
    actions: list[ActionBrief] = []


MeetingCreate.model_rebuild()
MeetingUpdate.model_rebuild()
ChangeVersionOut.model_rebuild()
ChangeDetail.model_rebuild()
